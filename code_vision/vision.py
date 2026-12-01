"""Laptop-friendly ARGUS vision runner with a configurable inference rate."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from code_vision.nanodet import NanoDet
from code_vision.person_memory import load_person_profiles, save_person_profile, validate_person_input


ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
IDENTITIES = ROOT / "identities"
NANODET_MODEL = MODELS / "object_detection" / "object_detection_nanodet_2022nov.onnx"
YUNET_MODEL = MODELS / "face_detection" / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL = MODELS / "face_recognition" / "face_recognition_sface_2021dec.onnx"
SCENE_FILE = ROOT / "latest_scene.json"

###what it can detect
COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
    "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard",
    "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)

###
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0, help="Windows camera number (default: 0)")
    parser.add_argument("--fps", type=float, default=5.0, help="Inference rate, capped at 10 FPS")
    parser.add_argument("--once", action="store_true", help="Process one camera frame and exit")
    parser.add_argument("--register", metavar="NAME", help="Register one person's face")
    parser.add_argument("--remember-person", action="store_true", help="Read name/info JSON from stdin and enroll one visible face")
    parser.add_argument("--no-preview", action="store_true", help="Do not open a preview window")
    parser.add_argument("--quiet", action="store_true", help="Do not print scene JSON to the terminal")
    parser.add_argument("--face-threshold", type=float, default=0.45)
    return parser.parse_args()

### main class for vision processing
class ArgusVision: 
    def __init__(self, face_threshold: float): ### check if model file == yes
        missing = [str(path) for path in (NANODET_MODEL, YUNET_MODEL, SFACE_MODEL) if not path.is_file()]
        if missing:
            raise FileNotFoundError("Missing model files:\n" + "\n".join(missing)) ### the missing model files list creat when not found

        self.objects = NanoDet(str(NANODET_MODEL))
        self.faces = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL), "", (320, 320), 0.8, 0.3, 5000
        )
        self.recognizer = cv2.FaceRecognizerSF.create(str(SFACE_MODEL), "")
        self.face_threshold = face_threshold
        self.previous_scene: dict | None = None
        IDENTITIES.mkdir(parents=True, exist_ok=True)
        self.identity_info: dict[str, str] = {}
        self.identity_aliases: dict[str, list[str]] = {}
        self.identities = self._load_identities()

    def _load_identities(self) -> dict[str, np.ndarray]: ### load the identities from the identities folder
        identities: dict[str, np.ndarray] = {}
        for path in IDENTITIES.glob("*.npy"):
            feature = np.load(path).astype(np.float32).reshape(1, -1)
            identities[path.stem] = feature
        for profile in load_person_profiles(IDENTITIES):
            name = profile['name']
            superseded = {alias.casefold() for alias in profile['supersedes']}
            superseded.add(name.casefold())
            for old_name in list(identities):
                if old_name.casefold() in superseded:
                    del identities[old_name]
                    self.identity_info.pop(old_name, None)
                    self.identity_aliases.pop(old_name, None)
            identities[name] = np.asarray(profile['embedding'], dtype=np.float32).reshape(1, -1)
            self.identity_info[name] = profile['info']
            self.identity_aliases[name] = profile['supersedes']
        return identities

    def detect_faces(self, frame: np.ndarray) -> np.ndarray: ### detect faces in the frame using the face detector
        height, width = frame.shape[:2]
        self.faces.setInputSize((width, height))
        _, faces = self.faces.detect(frame)
        return np.empty((0, 15), dtype=np.float32) if faces is None else faces

    def face_feature(self, frame: np.ndarray, face: np.ndarray) -> np.ndarray: ### extract the face feature from the detected face
        aligned = self.recognizer.alignCrop(frame, face)
        return self.recognizer.feature(aligned)

    def identify(self, feature: np.ndarray) -> tuple[str, float]: ### identify the person based on the extracted face feature
        best_name = "unknown"
        best_score = -1.0
        for name, known_feature in self.identities.items():
            score = float(
                self.recognizer.match(feature, known_feature, cv2.FaceRecognizerSF_FR_COSINE)
            )
            if score > best_score:
                best_name, best_score = name, score
        if best_score < self.face_threshold:
            return "unknown", max(best_score, 0.0)
        return best_name, best_score

    @staticmethod
    def _spatial_description(box: list[int], frame_shape: tuple[int, ...]) -> dict[str, str]: ### describe the spatial position of the detected object in the frame for the ai to understand (imperfect)
        frame_h, frame_w = frame_shape[:2]
        x1, y1, x2, y2 = box
        center_x = ((x1 + x2) / 2) / frame_w
        center_y = ((y1 + y2) / 2) / frame_h
        area_ratio = max(0, x2 - x1) * max(0, y2 - y1) / (frame_w * frame_h)
        horizontal = "left" if center_x < 0.34 else "right" if center_x > 0.66 else "center"
        vertical = "upper" if center_y < 0.34 else "lower" if center_y > 0.66 else "middle"
        distance = "very close" if area_ratio > 0.28 else "close" if area_ratio > 0.10 else "mid-distance" if area_ratio > 0.025 else "far"
        return {"position": f"{vertical} {horizontal}", "apparent_distance": distance}

    @staticmethod
    def _center(box: list[int]) -> tuple[float, float]:  ### creates boxes for the detect objects and faces to be drawn
        return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)

    def _changes(self, current: dict) -> list[str]:
        if self.previous_scene is None:
            return ["vision started"]
        changes = []
        previous_names = Counter(person["name"] for person in self.previous_scene["people"] if person["name"] != "unknown")
        current_names = Counter(person["name"] for person in current["people"] if person["name"] != "unknown")
        previous_objects = Counter(item["type"] for item in self.previous_scene["objects"])
        current_objects = Counter(item["type"] for item in current["objects"])
        for name in current_names - previous_names:
            changes.append(f"{name} appeared")
        for name in previous_names - current_names:
            changes.append(f"{name} is no longer visible")
        for label in current_objects - previous_objects:
            changes.append(f"{label} appeared")
        for label in previous_objects - current_objects:
            changes.append(f"{label} is no longer visible")
        return changes[:12]

    @staticmethod
    def _summary(people: list[dict], objects: list[dict]) -> str: ### sumarize for ai otherwise costs to many tokens
        known = [person["name"] for person in people if person["name"] != "unknown"]
        unknown_count = sum(person["name"] == "unknown" for person in people)
        parts = []
        if known:
            parts.append("Visible people: " + ", ".join(sorted(set(known))))
        if unknown_count:
            parts.append(f"{unknown_count} unidentified person{'s' if unknown_count != 1 else ''}")
        if objects:
            counts = Counter(item["type"] for item in objects)
            parts.append("Objects: " + ", ".join(
                f"{count} {label}" if count > 1 else label for label, count in counts.most_common(12)
            ))
        return ". ".join(parts) + ("." if parts else "No people or recognized objects are visible.")

    @staticmethod
    def _write_scene(scene: dict) -> None:
        temporary = SCENE_FILE.with_suffix(".tmp")
        temporary.write_text(json.dumps(scene, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(SCENE_FILE)

    def process(self, frame: np.ndarray) -> tuple[dict, np.ndarray]: ### the object main func for every detection thing gotta add relations etc.
        annotated = frame.copy()
        detected_objects = []
        for x1, y1, x2, y2, confidence, class_id in self.objects.detect(frame):
            class_index = int(class_id)
            label = COCO_CLASSES[class_index] if class_index < len(COCO_CLASSES) else str(class_index)
            box = [int(x1), int(y1), int(x2), int(y2)]
            detected_objects.append({
                "type": label,
                "confidence": round(float(confidence), 3),
                "box": box,
                **self._spatial_description(box, frame.shape),
            })
            cv2.rectangle(annotated, box[:2], box[2:], (60, 180, 255), 2)
            cv2.putText(annotated, f"{label} {confidence:.2f}", (box[0], max(20, box[1] - 7)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (60, 180, 255), 2)

        face_records = []
        for face in self.detect_faces(frame):
            feature = self.face_feature(frame, face)
            name, similarity = self.identify(feature)
            x, y, width, height = (int(value) for value in face[:4])
            face_records.append({"name": name, "identity_confidence": round(similarity, 3),
                                 "face_box": [x, y, x + width, y + height],
                                 "info": self.identity_info.get(name, '')})
            color = (80, 220, 80) if name != "unknown" else (80, 80, 255)
            cv2.rectangle(annotated, (x, y), (x + width, y + height), color, 2)
            cv2.putText(annotated, f"{name} {similarity:.2f}", (x, max(20, y - 7)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        people = []
        other_objects = []
        for item in detected_objects:
            if item["type"] != "person":
                other_objects.append(item)
                continue
            person = {"name": "unknown", **item}
            person.pop("type", None)
            matching_faces = []
            for face in face_records:
                face_x, face_y = self._center(face["face_box"])
                x1, y1, x2, y2 = item["box"]
                if x1 <= face_x <= x2 and y1 <= face_y <= y2:
                    matching_faces.append(face)
            if matching_faces:
                best_face = max(matching_faces, key=lambda value: value["identity_confidence"])
                person.update(best_face)
            people.append(person)

        matched_face_boxes = {tuple(person.get("face_box", [])) for person in people}
        for face in face_records:
            if tuple(face["face_box"]) not in matched_face_boxes:
                people.append({
                    **face,
                    "confidence": 0.0,
                    "box": face["face_box"],
                    **self._spatial_description(face["face_box"], frame.shape),
                })

        relationships = []
        frame_diagonal = float(np.hypot(frame.shape[1], frame.shape[0]))
        for person in people:
            person_center = self._center(person["box"])
            subject = person["name"] if person["name"] != "unknown" else "an unidentified person"
            for item in other_objects:
                object_center = self._center(item["box"])
                distance = np.hypot(person_center[0] - object_center[0], person_center[1] - object_center[1])
                if distance / frame_diagonal < 0.23:
                    relationships.append(f"{subject} is near a {item['type']}")

        observation = {
            "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "camera": {"width": int(frame.shape[1]), "height": int(frame.shape[0])},
            "summary": self._summary(people, other_objects),
            "people": people,
            "objects": other_objects,
            "relationships": list(dict.fromkeys(relationships))[:12],
        }
        observation["changes"] = self._changes(observation)
        self.previous_scene = observation
        self._write_scene(observation)
        return observation, annotated

    def remember_person(self, frame: np.ndarray, name: str, info: str) -> dict: ### remember the person and save the profile
        name, info = validate_person_input(name, info)
        faces = self.detect_faces(frame)
        if len(faces) != 1:
            raise ValueError(f"Registration needs exactly one visible face; detected {len(faces)}")
        feature = self.face_feature(frame, faces[0])
        previous_name, _ = self.identify(feature)
        aliases = set(self.identity_aliases.get(previous_name, []))
        aliases.update(self.identity_aliases.get(name, []))
        if previous_name != 'unknown' and previous_name.casefold() != name.casefold():
            aliases.add(previous_name)
        aliases = {alias for alias in aliases if alias.casefold() != name.casefold()}
        save_person_profile(name, info, feature, directory=IDENTITIES, supersedes=aliases)
        replaced = {alias.casefold() for alias in aliases} | {name.casefold()}
        for old_name in list(self.identities):
            if old_name.casefold() in replaced:
                del self.identities[old_name]
                self.identity_info.pop(old_name, None)
                self.identity_aliases.pop(old_name, None)
        self.identities[name] = feature
        self.identity_info[name] = info
        self.identity_aliases[name] = sorted(aliases)
        return {'status': 'saved', 'name': name, 'info': info}

    def register(self, frame: np.ndarray, name: str) -> Path: ### register id new
        faces = self.detect_faces(frame)
        if len(faces) != 1:
            raise ValueError(f"Registration needs exactly one visible face; detected {len(faces)}")
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip()).strip("_")
        if not safe_name:
            raise ValueError("The registration name is empty or invalid")
        feature = self.face_feature(frame, faces[0])
        path = IDENTITIES / f"{safe_name}.npy"
        np.save(path, feature)
        self.identities[safe_name] = feature
        return path


def open_camera(camera_number: int) -> cv2.VideoCapture:  ## open the cam (open cv from guide)
    capture = cv2.VideoCapture(camera_number, cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture.release()
        capture = cv2.VideoCapture(camera_number)
    if not capture.isOpened():
        raise RuntimeError(f"Could not open camera {camera_number}")
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


def main() -> int: ### run this all for vission
    args = parse_args()
    person = None
    if args.remember_person:
        person = json.load(sys.stdin)
        if not isinstance(person, dict) or set(person) != {'name', 'info'}:
            raise ValueError('Expected name and info in the person input')
        person['name'], person['info'] = validate_person_input(person['name'], person['info'])
    inference_fps = min(max(args.fps, 0.05), 10.0)
    interval = 1.0 / inference_fps
    vision = ArgusVision(args.face_threshold)
    capture = open_camera(args.camera)
    window_name = "ARGUS Vision - Q to quit"
    last_inference = 0.0
    displayed_frame = None

    try:
        for _ in range(10):
            capture.read()

        while True:
            ok, frame = capture.read()
            if not ok:
                raise RuntimeError("Camera stopped returning frames")

            now = time.monotonic()
            if now - last_inference >= interval:
                if person is not None:
                    result = vision.remember_person(frame, person['name'], person['info'])
                    print(json.dumps(result), flush=True)
                    return 0
                if args.register:
                    path = vision.register(frame, args.register)
                    print(f"Registered {args.register}: {path}")
                    return 0

                observation, displayed_frame = vision.process(frame)
                if not args.quiet:
                    print(json.dumps(observation, ensure_ascii=False), flush=True)
                last_inference = now
                if args.once:
                    return 0

            if not args.no_preview and displayed_frame is not None:
                cv2.imshow(window_name, displayed_frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    return 0
    finally:
        capture.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, RuntimeError, ValueError) as error:
        print(f"Vision error: {error}", file=sys.stderr)
        raise SystemExit(1)
