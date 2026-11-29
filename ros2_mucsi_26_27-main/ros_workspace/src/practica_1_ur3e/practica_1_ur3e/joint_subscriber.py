
import rclpy
import csv
from pathlib import Path
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_srvs.srv import Trigger

class JointSubscriber(Node):

    def __init__(self) -> None:
        super().__init__('joint_subscriber')

        self.arm_joints = {
            'shoulder_pan_joint',
            'shoulder_lift_joint',
            'elbow_joint',
            'wrist_1_joint',
            'wrist_2_joint',
            'wrist_3_joint'
        }

        self.subscription = self.create_subscription(
            JointState,
            '/joint_states',
            self.joint_callback,
            10
        )

        self.joint_positions: dict[str, float] = {}
        self.joint_velocities: dict[str, float] = {}
        self.joint_accelerations: dict[str, float] = {}

        self.previous_velocities: dict[str, float] = {}
        self.previous_timestamps: dict[str, float] = {}

        self.is_recording: bool = False
        self.csv_file = None
        self.csv_writer = None

        self.display_timer = self.create_timer(0.2, self.update_display)

        self.start_service = self.create_service(
            Trigger,
            'start_joint_recording',
            self.handle_start_recording
        )

        self.stop_service = self.create_service(
            Trigger,
            'stop_recording',
            self.handle_stop_recording
        )

        self.linear_service = self.create_service(
            Trigger,
            'start_linear_recording',
            self.handle_start_linear_recording
        )

        self.circular_service = self.create_service(
            Trigger,
            'start_circular_recording',
            self.handle_start_circular_recording
        )

        print("\033[?25l", end="", flush=True)
    
    def handle_start_linear_recording(self, request: Trigger.Request, response: Trigger.Response) -> Trigger.Response:

        if self.is_recording:
            response.success = False
            response.message = "Ya hay una grabación activa."
            return response

        self.start_recording("lineal")

        response.success = True
        response.message = "Grabación Lineal iniciada."
        return response

    def joint_callback(self, msg: JointState) -> None:
       
        timestamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9

        for name, position, velocity in zip(
            msg.name, msg.position, msg.velocity
        ):
            if name not in self.arm_joints:
                continue

            delta_time = None
            acceleration = None

            if name in self.previous_velocities:
                previous_velocity = self.previous_velocities[name]
                previous_time = self.previous_timestamps[name]

                delta_time = timestamp - previous_time

                if delta_time > 0:
                    acceleration = (velocity - previous_velocity) / delta_time

            if acceleration is not None:
                self.joint_accelerations[name] = acceleration
            else:
                self.joint_accelerations.pop(name, None)

            self.joint_positions[name] = position
            self.joint_velocities[name] = velocity

            self.previous_velocities[name] = velocity
            self.previous_timestamps[name] = timestamp

            if self.is_recording and self.csv_writer is not None:
                acceleration = self.joint_accelerations.get(name)

                self.csv_writer.writerow([
                    timestamp,
                    name,
                    position,
                    velocity,
                    acceleration if acceleration is not None else "",
                    delta_time if delta_time is not None and delta_time > 0 else ""
                ])

    def update_display(self) -> None:
        
        if not self.joint_positions:
            return

        lines = [
            "=== ESTADO DE LAS ARTICULACIONES DEL UR3e ===",
            "",
            (
                f"{'ARTICULACION':<25}"
                f"{'POSICION (rad)':>17}"
                f"{'VELOCIDAD (rad/s)':>21}"
                f"{'ACELERACION (rad/s²)':>24}"
            ),
            "-" * 87
        ]

        for name, position in self.joint_positions.items():
            velocity = self.joint_velocities.get(name, 0.0)
            acceleration = self.joint_accelerations.get(name)

            acceleration_text = (
                f"{acceleration:.4f}" if acceleration is not None else "N/D"
            )

            lines.append(
                f"{name:<25}"
                f"{position:>17.4f}"
                f"{velocity:>21.4f}"
                f"{acceleration_text:>24}"
            )

        print("\033[H" + "\n".join(lines) + "\033[J", end="", flush=True)

    def start_recording(self, trajectory_name: str) -> None:
        
        if self.is_recording:
            self.get_logger().warning("Ya hay una grabación activa.")
            return

        data_dir = Path.home() / "ros_workspace" / "src" / "practica_1_ur3e" / "datos"
        data_dir.mkdir(parents=True, exist_ok=True)

        file_path = data_dir / f"trayectoria_{trajectory_name}.csv"

        self.csv_file = open(file_path, "w", newline="", encoding="utf-8")
        self.csv_writer = csv.writer(self.csv_file)

        self.csv_writer.writerow([
            "timestamp",
            "joint_name",
            "position_rad",
            "velocity_rad_s",
            "acceleration_rad_s2",
            "delta_time_s"
        ])

        self.previous_velocities.clear()
        self.previous_timestamps.clear()
        self.joint_accelerations.clear()

        self.is_recording = True

    def stop_recording(self) -> None:

        if not self.is_recording:
            return

        self.is_recording = False

        if self.csv_file is not None:
            self.csv_file.close()

        self.csv_file = None
        self.csv_writer = None
        
    def handle_start_recording(
        self,
        request: Trigger.Request,
        response: Trigger.Response
    ) -> Trigger.Response:
        """Atiende una solicitud para iniciar la grabación Joint."""

        if self.is_recording:
            response.success = False
            response.message = "Ya hay una grabación activa."
            return response

        self.start_recording("joint")

        response.success = True
        response.message = "Grabación Joint iniciada."
        return response


    def handle_stop_recording(
        self,
        request: Trigger.Request,
        response: Trigger.Response
    ) -> Trigger.Response:
        """Atiende una solicitud para detener la grabación."""

        if not self.is_recording:
            response.success = False
            response.message = "No hay ninguna grabación activa."
            return response

        self.stop_recording()

        response.success = True
        response.message = "Grabación detenida."
        return response

    def handle_start_circular_recording(
        self,
        request: Trigger.Request,
        response: Trigger.Response
    ) -> Trigger.Response:

        if self.is_recording:
            response.success = False
            response.message = "Ya hay una grabación activa."
            return response

        self.start_recording("circular")

        response.success = True
        response.message = "Grabación Circular iniciada."
        return response
def main(args=None) -> None:

    rclpy.init(args=args)
    node = JointSubscriber()

    print("\033[2J\033[H", end="", flush=True)

    try:
        rclpy.spin(node)

    except KeyboardInterrupt:
        pass

    finally:
        print("\033[?25h", end="", flush=True)

        node.stop_recording()
        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
