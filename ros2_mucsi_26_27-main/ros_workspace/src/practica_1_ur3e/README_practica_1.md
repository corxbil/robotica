# Práctica 1 — UR3e con ROS 2

Este proyecto recoge **posición, velocidad y aceleración** de las seis articulaciones del UR3e mientras ejecuta trayectorias **Joint, Lineal y Circular**.

## Requisitos

Tener arrancado el entorno de simulación del repositorio (Docker, ROS 2 Jazzy, MoveIt 2 y RViz).

## Cómo utilizarlo

Desde una terminal del contenedor, compila el workspace:

```bash
cd ~/ros_workspace
colcon build --packages-up-to practica_1_ur3e
source install/setup.bash
```

**Terminal 1 — Iniciar la recogida de datos:**

```bash
ros2 run practica_1_ur3e joint_subscriber
```

**Terminal 2 — Ejecutar una trayectoria** (primero carga el entorno con `source ~/ros_workspace/install/setup.bash`):

```bash
# Joint
ros2 run practica_1_ur3e trajectory_controller --ros-args -p trajectory_type:=joint

# Lineal
ros2 run practica_1_ur3e trajectory_controller --ros-args -p trajectory_type:=lineal

# Circular
ros2 run practica_1_ur3e trajectory_controller --ros-args -p trajectory_type:=circular
```

Ejecuta **una trayectoria cada vez**, con la simulación activa. Para detener el suscriptor, pulsa `Ctrl + C`.

## Resultados

Los archivos CSV se guardan en `src/practica_1_ur3e/datos/`:

- `trayectoria_joint.csv`
- `trayectoria_lineal.csv`
- `trayectoria_circular.csv`

Cada CSV incluye tiempo, articulación, posición, velocidad, aceleración estimada e intervalo de tiempo. **Una nueva ejecución sobrescribe el CSV anterior del mismo tipo.** El registro filtra los periodos en reposo y conserva unas pocas muestras alrededor del movimiento.

Además, el nodo publica un mensaje personalizado en `/ur3e/joint_kinematics`. Para comprobarlo:

```bash
ros2 topic echo /ur3e/joint_kinematics --once
```
