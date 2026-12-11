import cv2
import numpy as np

W, H, FPS, SEC = 640, 480, 10, 24
out = cv2.VideoWriter("/kaggle/working/drone_vlm_agent/synthetic_patrol.mp4",
                      cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))

def draw_base(t):
    frame = np.full((H, W, 3), (42, 62, 42), dtype=np.uint8)  # dark night grass/yard
    # Driveway & parking pad
    cv2.rectangle(frame, (220, 0), (420, 480), (75, 75, 80), -1)
    # Perimeter fence & Main Gate
    cv2.rectangle(frame, (20, 90), (620, 98), (160, 160, 170), -1)
    cv2.rectangle(frame, (230, 86), (410, 102), (40, 180, 220), -1)
    cv2.putText(frame, "MAIN GATE", (265, 78), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (220, 220, 220), 2)
    # Garage building
    cv2.rectangle(frame, (445, 250), (605, 420), (110, 105, 100), -1)
    cv2.putText(frame, "GARAGE", (485, 340), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (240, 240, 240), 2)
    cv2.putText(frame, f"CAM-01 NIGHT IR | t={t:04.1f}s", (15, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 255, 200), 1)
    return frame

def draw_red_car(frame, x, y, label="RED CAR AP32CH"):
    # BGR: bright red body (35, 35, 220) + windshield (140, 140, 255)
    cv2.rectangle(frame, (x, y), (x + 52, y + 88), (35, 35, 220), -1)
    cv2.rectangle(frame, (x + 6, y + 16), (x + 46, y + 42), (140, 140, 255), -1)
    cv2.putText(frame, label, (x - 32, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (150, 170, 255), 1)

def draw_tiger(frame, x, y):
    # BGR: orange body (20, 135, 245) with dark stripes
    cv2.ellipse(frame, (x, y), (22, 11), 0, 0, 360, (20, 135, 245), -1)
    for sx in (-10, -2, 6):
        cv2.line(frame, (x + sx, y - 8), (x + sx, y + 8), (15, 20, 30), 2)
    cv2.putText(frame, "TIGER (WILDLIFE)", (x - 38, y - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 200, 255), 1)

def draw_person(frame, x, y):
    cv2.circle(frame, (x, y), 11, (60, 80, 240), -1)
    cv2.circle(frame, (x, y), 15, (60, 80, 240), 1)
    cv2.putText(frame, "PERSON", (x - 25, y - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 140, 255), 1)

for f in range(FPS * SEC):
    t = f / FPS
    img = draw_base(t)
    # 0-4.5s: Red car AP32CH 1st entry through Main Gate
    if 0.0 <= t < 4.5:
        y = int(20 + (t / 4.5) * 260)
        draw_red_car(img, 292, y)
    # 6-10s: Tiger crossing left perimeter yard
    elif 6.0 <= t < 10.0:
        x = int(40 + ((t - 6.0) / 4.0) * 150)
        draw_tiger(img, x, 220)
    # 12-16.5s: Same red car AP32CH 2nd entry
    elif 12.0 <= t < 16.5:
        y = int(20 + ((t - 12.0) / 4.5) * 260)
        draw_red_car(img, 292, y)
    # 18-24s: Person pacing & loitering at Main Gate at midnight
    elif 18.0 <= t <= 24.0:
        px = int(310 + 35 * np.sin((t - 18.0) * 2.5))
        draw_person(img, px, 118)
    out.write(img)

out.release()
print("Saved updated /kaggle/working/drone_vlm_agent/synthetic_patrol.mp4")
