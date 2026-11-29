
import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient

from sensor_msgs.msg import JointState
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import Constraints, JointConstraint, MoveItErrorCodes
from std_srvs.srv import Trigger


class TrajectoryController(Node):

    JOINT_NAMES = [
        "shoulder_pan_joint",
        "shoulder_lift_joint",
        "elbow_joint",
        "wrist_1_joint",
        "wrist_2_joint",
        "wrist_3_joint"
    ]

    def __init__(self) -> None:
        super().__init__("trajectory_controller")

        self.positions: dict[str, float] = {}

        self.subscription = self.create_subscription(
            JointState,
            "/joint_states",
            self.joint_callback,
            10
        )

        self.move_client = ActionClient(
            self,
            MoveGroup,
            "move_action"
        )

        self.start_client = self.create_client(
            Trigger, '/start_joint_recording'
        )

        self.stop_client = self.create_client(
            Trigger, '/stop_recording'
        )

    def joint_callback(self, msg: JointState) -> None:
        for name, position in zip(msg.name, msg.position):
            if name in self.JOINT_NAMES:
                self.positions[name] = position

    def execute_joint_trajectory(self) -> bool:

        self.get_logger().info("Esperando posiciones del robot...")

        while not all(name in self.positions for name in self.JOINT_NAMES):
            rclpy.spin_once(self, timeout_sec=0.1)

        # Partimos de la configuración actual del robot.
        target = [self.positions[name] for name in self.JOINT_NAMES]

        # Modificamos ligeramente la articulación de la base.
        target[0] += 0.15

        constraints = Constraints()

        for name, position in zip(self.JOINT_NAMES, target):
            constraints.joint_constraints.append(
                JointConstraint(
                    joint_name=name,
                    position=float(position),
                    tolerance_above=0.001,
                    tolerance_below=0.001,
                    weight=1.0
                )
            )

        goal = MoveGroup.Goal()
        goal.request.group_name = "robot"
        goal.request.goal_constraints.append(constraints)
        goal.request.num_planning_attempts = 10
        goal.request.allowed_planning_time = 5.0
        goal.request.max_velocity_scaling_factor = 0.1
        goal.request.max_acceleration_scaling_factor = 0.1
        goal.request.start_state.is_diff = True

        goal.planning_options.planning_scene_diff.is_diff = True
        goal.planning_options.planning_scene_diff.robot_state.is_diff = True
        goal.planning_options.plan_only = False

        self.get_logger().info("Esperando al servidor MoveIt 2...")
        self.move_client.wait_for_server()

        self.get_logger().info("Solicitando trayectoria Joint...")

        future = self.move_client.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, future)

        goal_handle = future.result()

        if goal_handle is None or not goal_handle.accepted:
            self.get_logger().error("MoveIt ha rechazado el movimiento.")
            return False

        result_future = goal_handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future)

        result = result_future.result()

        success = (
            result is not None
            and result.result.error_code.val == MoveItErrorCodes.SUCCESS
        )

        if success:
            self.get_logger().info("Trayectoria Joint completada.")
        else:
            self.get_logger().error("No se pudo completar la trayectoria.")

        return success
    def set_recording(self, start: bool) -> bool:

        client = self.start_client if start else self.stop_client

        if not client.wait_for_service(timeout_sec=5.0):
            self.get_logger().error("Servicio de grabación no disponible.")
            return False

        future = client.call_async(Trigger.Request())
        rclpy.spin_until_future_complete(self, future)

        response = future.result()

        if response is None:
            self.get_logger().error("No se recibió respuesta del servicio.")
            return False

        self.get_logger().info(response.message)
        return response.success

def main(args=None) -> None:

    rclpy.init(args=args)
    node = TrajectoryController()

    try:
        if node.set_recording(True):
            try:
                node.execute_joint_trajectory()
            finally:
                node.set_recording(False)

    except KeyboardInterrupt:
        pass

    finally:
        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()