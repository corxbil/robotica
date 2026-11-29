#!/usr/bin/python3
"""Primer programa: mover el robot, leer su pose y usar la pinza."""

import copy
from math import pi

import rclpy

from control_robot import ControlRobot

rclpy.init()
control = ControlRobot()  # espera a que MoveIt esté listo y añade el suelo

# 1. Posición inicial (ángulos de las 6 articulaciones, en radianes)
print("Yendo a la posición inicial...")
control.mover_articulaciones([0, -pi / 2, -pi / 2, -pi / 2, pi / 2, 0])

# 2. Leer dónde está el extremo del robot (respecto a "world", en metros)
pose = control.pose_actual()
print(f"Posición del extremo: x={pose.position.x:.3f} y={pose.position.y:.3f} z={pose.position.z:.3f}")

# 3. Abrir la pinza (anchura en mm de 0 a 100, fuerza en N)
print("Abriendo pinza...")
control.mover_pinza(100.0, 40.0)

# 4. Bajar 5 cm
print("Bajando...")
objetivo = copy.deepcopy(pose)
objetivo.position.z -= 0.05
control.mover_a_pose(objetivo)

# 5. Cerrar la pinza (como si cogiera algo)
print("Cerrando pinza...")
control.mover_pinza(20.0, 40.0)

# 6. Subir y desplazarse 10 cm en Y en línea recta
print("Moviendo en línea recta...")
p1 = copy.deepcopy(objetivo)
p1.position.z += 0.05
p2 = copy.deepcopy(p1)
p2.position.y += 0.10
control.mover_trayectoria([p1, p2])

print("¡Hecho!")
control.ejecutor.shutdown()
control.destroy_node()
rclpy.shutdown()
