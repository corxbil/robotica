import csv
from collections import deque
from pathlib import Path
from typing import TextIO

import rclpy
from practica_1_interfaces.msg import JointKinematics
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_srvs.srv import Trigger


class JointSubscriber(Node):
    """Procesa los estados articulares y registra trayectorias del UR3e."""

    JOINT_NAMES = (
        'shoulder_pan_joint',
        'shoulder_lift_joint',
        'elbow_joint',
        'wrist_1_joint',
        'wrist_2_joint',
        'wrist_3_joint',
    )

    def __init__(self) -> None:
        super().__init__('joint_subscriber')

        self.arm_joints = set(self.JOINT_NAMES)
        self.joint_positions: dict[str, float] = {}
        self.joint_velocities: dict[str, float] = {}
        self.joint_accelerations: dict[str, float] = {}
        self.velocity_history: dict[str, deque[tuple[float, float]]] = {
            name: deque() for name in self.JOINT_NAMES
        }
        self.acceleration_window_s = 0.02
        self.is_recording = False
        self.velocity_threshold = 0.005
        self.pre_motion_buffer: deque[list[list]] = deque(maxlen=5)
        self.post_motion_samples = 5
        self.post_motion_remaining = 0
        self.motion_active = False
        self.csv_file: TextIO | None = None
        self.csv_writer = None

        self.subscription = self.create_subscription(
            JointState, '/joint_states', self.joint_callback, 10
        )
        self.kinematics_publisher = self.create_publisher(
            JointKinematics, '/ur3e/joint_kinematics', 10
        )
        self.display_timer = self.create_timer(0.2, self.update_display)

        self.start_service = self.create_service(
            Trigger, 'start_joint_recording', self.handle_start_recording
        )
        self.linear_service = self.create_service(
            Trigger, 'start_linear_recording', self.handle_start_linear_recording
        )
        self.circular_service = self.create_service(
            Trigger, 'start_circular_recording', self.handle_start_circular_recording
        )
        self.stop_service = self.create_service(
            Trigger, 'stop_recording', self.handle_stop_recording
        )

        print('\033[?25l', end='', flush=True)

    def calculate_acceleration(
        self, name: str, timestamp: float, velocity: float
    ) -> tuple[float | None, float | None]:
        """Estima la aceleración con una diferencia temporal de unos 20 ms."""
        history = self.velocity_history[name]

        if history and timestamp <= history[-1][0]:
            history.clear()

        history.append((timestamp, velocity))

        while len(history) > 1 and (
            timestamp - history[1][0] >= self.acceleration_window_s
        ):
            history.popleft()

        delta_time = timestamp - history[0][0]
        if delta_time < self.acceleration_window_s:
            return None, None

        acceleration = (velocity - history[0][1]) / delta_time
        return acceleration, delta_time

    def joint_callback(self, msg: JointState) -> None:
        """Actualiza magnitudes, publica el mensaje y filtra muestras del CSV."""
        if len(msg.name) != len(msg.position) or len(msg.name) != len(msg.velocity):
            return

        samples = {
            name: (position, velocity)
            for name, position, velocity in zip(
                msg.name, msg.position, msg.velocity
            )
            if name in self.arm_joints
        }
        if len(samples) != len(self.JOINT_NAMES):
            return

        timestamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        rows = []
        is_moving = any(
            abs(velocity) > self.velocity_threshold
            for position, velocity in samples.values()
        )

        for name in self.JOINT_NAMES:
            position, velocity = samples[name]
            acceleration, delta_time = self.calculate_acceleration(
                name, timestamp, velocity
            )

            self.joint_positions[name] = position
            self.joint_velocities[name] = velocity
            if acceleration is None:
                self.joint_accelerations.pop(name, None)
            else:
                self.joint_accelerations[name] = acceleration

            rows.append([
                timestamp,
                name,
                position,
                velocity,
                acceleration if acceleration is not None else '',
                delta_time if delta_time is not None else '',
            ])

        self.publish_kinematics(msg)

        if not self.is_recording or self.csv_writer is None:
            return

        if is_moving:
            if not self.motion_active:
                for buffered_rows in self.pre_motion_buffer:
                    self.csv_writer.writerows(buffered_rows)
                self.pre_motion_buffer.clear()

            self.csv_writer.writerows(rows)
            self.motion_active = True
            self.post_motion_remaining = self.post_motion_samples

        elif self.motion_active and self.post_motion_remaining > 0:
            self.csv_writer.writerows(rows)
            self.post_motion_remaining -= 1
            if self.post_motion_remaining == 0:
                self.motion_active = False

        else:
            self.pre_motion_buffer.append(rows)

    def publish_kinematics(self, msg: JointState) -> None:
        """Publica posición, velocidad y aceleración de las seis articulaciones."""
        kinematics_msg = JointKinematics()
        kinematics_msg.header = msg.header
        kinematics_msg.joint_names = list(self.JOINT_NAMES)
        kinematics_msg.positions = [
            self.joint_positions[name] for name in self.JOINT_NAMES
        ]
        kinematics_msg.velocities = [
            self.joint_velocities[name] for name in self.JOINT_NAMES
        ]
        kinematics_msg.accelerations = [
            self.joint_accelerations.get(name, float('nan'))
            for name in self.JOINT_NAMES
        ]
        self.kinematics_publisher.publish(kinematics_msg)

    def update_display(self) -> None:
        """Actualiza la tabla de magnitudes articulares en la terminal."""
        if not self.joint_positions:
            return

        lines = [
            '=== ESTADO DE LAS ARTICULACIONES DEL UR3e ===',
            '',
            (
                f"{'ARTICULACION':<25}"
                f"{'POSICION (rad)':>17}"
                f"{'VELOCIDAD (rad/s)':>21}"
                f"{'ACELERACION (rad/s²)':>24}"
            ),
            '-' * 87,
        ]

        for name in self.JOINT_NAMES:
            if name not in self.joint_positions:
                continue
            position = self.joint_positions[name]
            velocity = self.joint_velocities.get(name, 0.0)
            acceleration = self.joint_accelerations.get(name)
            acceleration_text = (
                f'{acceleration:.4f}' if acceleration is not None else 'N/D'
            )
            lines.append(
                f'{name:<25}'
                f'{position:>17.4f}'
                f'{velocity:>21.4f}'
                f'{acceleration_text:>24}'
            )

        print('\033[H' + '\n'.join(lines) + '\033[J', end='', flush=True)

    def start_recording(self, trajectory_name: str) -> None:
        """Crea un archivo CSV e inicia el registro de una trayectoria."""
        if self.is_recording:
            self.get_logger().warning('Ya hay una grabación activa.')
            return

        data_dir = (
            Path.home() / 'ros_workspace' / 'src' / 'practica_1_ur3e' / 'datos'
        )
        data_dir.mkdir(parents=True, exist_ok=True)
        file_path = data_dir / f'trayectoria_{trajectory_name}.csv'

        self.csv_file = open(file_path, 'w', newline='', encoding='utf-8')
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_writer.writerow([
            'timestamp',
            'joint_name',
            'position_rad',
            'velocity_rad_s',
            'acceleration_rad_s2',
            'delta_time_s',
        ])

        for history in self.velocity_history.values():
            history.clear()
        self.joint_accelerations.clear()
        self.pre_motion_buffer.clear()
        self.post_motion_remaining = 0
        self.motion_active = False
        self.is_recording = True

    def stop_recording(self) -> None:
        """Detiene la grabación y cierra su archivo."""
        if not self.is_recording:
            return

        self.is_recording = False
        if self.csv_file is not None:
            self.csv_file.close()
        self.csv_file = None
        self.csv_writer = None
        self.pre_motion_buffer.clear()
        self.post_motion_remaining = 0
        self.motion_active = False

    def handle_start_recording(
        self, request: Trigger.Request, response: Trigger.Response
    ) -> Trigger.Response:
        """Inicia la grabación de una trayectoria Joint."""
        return self._handle_start('joint', response)

    def handle_start_linear_recording(
        self, request: Trigger.Request, response: Trigger.Response
    ) -> Trigger.Response:
        """Inicia la grabación de una trayectoria Lineal."""
        return self._handle_start('lineal', response)

    def handle_start_circular_recording(
        self, request: Trigger.Request, response: Trigger.Response
    ) -> Trigger.Response:
        """Inicia la grabación de una trayectoria Circular."""
        return self._handle_start('circular', response)

    def _handle_start(
        self, trajectory_name: str, response: Trigger.Response
    ) -> Trigger.Response:
        """Gestiona el inicio de grabación de cualquier tipo de trayectoria."""
        if self.is_recording:
            response.success = False
            response.message = 'Ya hay una grabación activa.'
            return response

        self.start_recording(trajectory_name)
        response.success = True
        response.message = f'Grabación {trajectory_name} iniciada.'
        return response

    def handle_stop_recording(
        self, request: Trigger.Request, response: Trigger.Response
    ) -> Trigger.Response:
        """Atiende una solicitud para detener la grabación."""
        if not self.is_recording:
            response.success = False
            response.message = 'No hay ninguna grabación activa.'
            return response

        self.stop_recording()
        response.success = True
        response.message = 'Grabación detenida.'
        return response


def main(args=None) -> None:
    """Inicia el suscriptor y libera sus recursos al finalizar."""
    rclpy.init(args=args)
    node = JointSubscriber()
    print('\033[2J\033[H', end='', flush=True)

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        print('\033[?25h', end='', flush=True)
        node.stop_recording()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
