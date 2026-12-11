"""The duck's joints, in robotd's order (duck-ipc-proto JOINT_NAMES; the body server's is the same): the legs, neck, head and mouth.
Its own module so the plugins (learned) and the navigator's run log both read it without importing each other (RFC-0038 step 2)."""

JOINTS = ("left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
          "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
          "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle")
