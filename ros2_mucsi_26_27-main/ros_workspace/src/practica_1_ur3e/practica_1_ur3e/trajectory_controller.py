
import rclpy
from math import cos, sin, pi
from rclpy.node import Node
from rclpy.action import ActionClient

from sensor_msgs.msg import JointState
from moveit_msgs.action import MoveGroup, ExecuteTrajectory
from moveit_msgs.msg import Constraints, JointConstraint, MoveItErrorCodes
from moveit_msgs.srv import GetCartesianPath
from std_srvs.srv import Trigger
from geometry_msgs.msg import Pose
from tf2_ros import Buffer, TransformListener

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

        self.cartesian_client = self.create_client(
            GetCartesianPath,
            "compute_cartesian_path"
        )

        self.execute_client = ActionClient(
            self,
            ExecuteTrajectory,
            "execute_trajectory"
        )

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)

        self.start_client = self.create_client(
            Trigger, '/start_joint_recording'
        )

        self.stop_client = self.create_client(
            Trigger, '/stop_recording'
        )

        self.start_linear_client = self.create_client(
            Trigger, '/start_linear_recording'
        )

        self.start_circular_client = self.create_client(
            Trigger, '/start_circular_recording'
        )

    def joint_callback(self, msg: JointState) -> None:
        for name, position in zip(msg.name, msg.position):
            if name in self.JOINT_NAMES:
                self.positions[name] = position

    def execute_joint_trajectory(self, target_joints: list[float] | None = None) -> bool:

        self.get_logger().info("Esperando posiciones del robot...")

        while not all(name in self.positions for name in self.JOINT_NAMES):
            rclpy.spin_once(self, timeout_sec=0.1)

        if target_joints is None:
            target = [self.positions[name] for name in self.JOINT_NAMES]
            target[0] += 0.15
        else:
            target = target_joints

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


    def execute_linear_trajectory(self, circular: bool = False) -> bool:

        from rclpy.time import Time

        reference_frame = "world"
        end_effector = "wrist_3_link"

        self.get_logger().info("Esperando posición del efector final...")

        while not self.tf_buffer.can_transform(
            reference_frame, end_effector, Time()
        ):
            rclpy.spin_once(self, timeout_sec=0.1)

        transform = self.tf_buffer.lookup_transform(
            reference_frame, end_effector, Time()
        )

        initial_pose = Pose()
        initial_pose.position.x = transform.transform.translation.x
        initial_pose.position.y = transform.transform.translation.y
        initial_pose.position.z = transform.transform.translation.z
        initial_pose.orientation = transform.transform.rotation

        self.get_logger().info(
            f"Posición inicial del efector: "
            f"X={initial_pose.position.x:.4f}, "
            f"Y={initial_pose.position.y:.4f}, "
            f"Z={initial_pose.position.z:.4f}"
        )

        self.get_logger().info(
            "Posiciones articulares actuales: "
            + str({
                name: round(self.positions[name], 4)
                for name in self.JOINT_NAMES
                if name in self.positions
            })
        )

        waypoints = [initial_pose]

        if circular:
            radius = 0.02
            num_points = 16
            center_x = initial_pose.position.x - radius
            center_y = initial_pose.position.y

            for i in range(1, num_points + 1):
                angle = (pi / 2) * i / num_points
                pose = Pose()
                pose.position.x = center_x + radius * cos(angle)
                pose.position.y = center_y + radius * sin(angle)
                pose.position.z = initial_pose.position.z
                pose.orientation = initial_pose.orientation
                waypoints.append(pose)
        else:
            target_pose = Pose()
            target_pose.position.x = initial_pose.position.x
            target_pose.position.y = initial_pose.position.y
            target_pose.position.z = initial_pose.position.z - 0.01
            target_pose.orientation = initial_pose.orientation
            waypoints.append(target_pose)

        request = GetCartesianPath.Request()
        request.header.frame_id = reference_frame
        request.start_state.is_diff = True
        request.group_name = "robot"
        request.link_name = end_effector
        request.waypoints = waypoints
        request.max_step = 0.005
        request.jump_threshold = 0.0
        request.avoid_collisions = True
        request.max_velocity_scaling_factor = 0.1
        request.max_acceleration_scaling_factor = 0.1

        trajectory_label = "Circular" if circular else "Lineal"
        self.get_logger().info(f"Calculando trayectoria {trajectory_label}...")

        if not self.cartesian_client.wait_for_service(timeout_sec=5.0):
            self.get_logger().error("Servicio cartesiano no disponible.")
            return False

        future = self.cartesian_client.call_async(request)
        rclpy.spin_until_future_complete(self, future)

        response = future.result()

        if response is None:
            self.get_logger().error(
                "No se ha recibido respuesta de MoveIt."
            )
            return False

        self.get_logger().info(
            f"Fracción de trayectoria calculada: {response.fraction:.4f}"
        )

        self.get_logger().info(
            f"Código de error MoveIt: {response.error_code.val}"
        )

        if response.fraction < 0.999:
            self.get_logger().error(
                f"No se pudo planificar la trayectoria {trajectory_label} completa."
            )
            return False

        goal = ExecuteTrajectory.Goal()
        goal.trajectory = response.solution

        if not self.execute_client.wait_for_server(timeout_sec=5.0):
            self.get_logger().error("Servidor de ejecución no disponible.")
            return False

        self.get_logger().info(f"Ejecutando trayectoria {trajectory_label}...")

        future = self.execute_client.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, future)
        goal_handle = future.result()

        if goal_handle is None or not goal_handle.accepted:
            self.get_logger().error(f"Trayectoria {trajectory_label} rechazada.")
            return False

        result_future = goal_handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future)
        result = result_future.result()

        success = (
            result is not None
            and result.result.error_code.val == MoveItErrorCodes.SUCCESS
        )

        if success:
            self.get_logger().info(f"Trayectoria {trajectory_label} completada.")
        else:
            self.get_logger().error(f"Error ejecutando trayectoria {trajectory_label}.")

        return success

    def set_recording(self, start: bool, trajectory_type: str = "joint") -> bool:

        if not start:
            client = self.stop_client
        elif trajectory_type == "lineal":
            client = self.start_linear_client
        elif trajectory_type == "circular":
            client = self.start_circular_client
        else:
            client = self.start_client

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

    node.declare_parameter("trajectory_type", "joint")
    trajectory_type = (
        node.get_parameter("trajectory_type").value
    )

    movements = {
        "joint": node.execute_joint_trajectory,
        "lineal": node.execute_linear_trajectory,
        "circular": lambda: node.execute_linear_trajectory(circular=True)
    }

    try:
        if trajectory_type not in movements:
            node.get_logger().error("Tipo de trayectoria no válido.")
            return
        if trajectory_type in ("lineal", "circular"):

            initial_joints = [
                0.0,
                -pi / 2,
                -pi / 2,
                -pi / 2,
                pi / 2,
                0.0
            ]

            node.get_logger().info(
                f"Preparando posición inicial para trayectoria {trajectory_type}..."
            )

            if not node.execute_joint_trajectory(initial_joints):
                node.get_logger().error(
                    "No se pudo alcanzar la posición inicial."
                )
                return

        if node.set_recording(True, trajectory_type):
            try:
                movements[trajectory_type]()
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