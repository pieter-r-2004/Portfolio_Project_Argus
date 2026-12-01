"""NanoDet OpenCV-DNN wrapper.
Ccoppied and Adapted from OpenCV Zoo NanoDet example:
https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet
"""

from __future__ import annotations

import cv2
import numpy as np


class NanoDet:
    INPUT_SIZE = (416, 416)

    def __init__(self, model_path: str, confidence: float = 0.35, iou: float = 0.6):
        self.strides = (8, 16, 32, 64)
        self.reg_max = 7
        self.confidence = confidence
        self.iou = iou
        self.project = np.arange(self.reg_max + 1)
        self.mean = np.array([103.53, 116.28, 123.675], dtype=np.float32).reshape(1, 1, 3)
        self.std = np.array([57.375, 57.12, 58.395], dtype=np.float32).reshape(1, 1, 3)
        self.net = cv2.dnn.readNet(model_path)
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        self.anchors = [self._make_anchors(stride) for stride in self.strides]

    def _make_anchors(self, stride: int) -> np.ndarray:
        feature_h = self.INPUT_SIZE[1] // stride
        feature_w = self.INPUT_SIZE[0] // stride
        x_grid, y_grid = np.meshgrid(
            np.arange(feature_w) * stride,
            np.arange(feature_h) * stride,
        )
        center_x = x_grid.flatten() + 0.5 * (stride - 1)
        center_y = y_grid.flatten() + 0.5 * (stride - 1)
        return np.column_stack((center_x, center_y))

    def detect(self, frame: np.ndarray) -> np.ndarray:
        original_h, original_w = frame.shape[:2]
        resized = cv2.resize(frame, self.INPUT_SIZE)
        normalized = (resized.astype(np.float32) - self.mean) / self.std
        self.net.setInput(cv2.dnn.blobFromImage(normalized))
        outputs = self.net.forward(self.net.getUnconnectedOutLayersNames())
        detections = self._post_process(outputs)
        if detections.size == 0:
            return detections

        detections[:, [0, 2]] *= original_w / self.INPUT_SIZE[0]
        detections[:, [1, 3]] *= original_h / self.INPUT_SIZE[1]
        return detections

    def _post_process(self, outputs: list[np.ndarray]) -> np.ndarray:
        # OpenCV 4 commonly returns alternating score/box tensors, while the
        # OpenCV 5 graph engine groups all score tensors before all box tensors.
        # Identify them by their final dimensions so both layouts work.
        class_scores = sorted(
            (output for output in outputs if output.shape[-1] == 80),
            key=lambda output: output.shape[-2],
            reverse=True,
        )
        box_predictions = sorted(
            (output for output in outputs if output.shape[-1] == 4 * (self.reg_max + 1)),
            key=lambda output: output.shape[-2],
            reverse=True,
        )
        if not class_scores or len(class_scores) != len(box_predictions):
            raise RuntimeError("NanoDet returned an unexpected output layout")
        all_boxes: list[np.ndarray] = []
        all_scores: list[np.ndarray] = []

        for stride, scores, boxes, anchors in zip(
            self.strides, class_scores, box_predictions, self.anchors
        ):
            scores = np.squeeze(scores, axis=0) if scores.ndim == 3 else scores
            boxes = np.squeeze(boxes, axis=0) if boxes.ndim == 3 else boxes

            distributions = boxes.reshape(-1, self.reg_max + 1)
            distributions -= distributions.max(axis=1, keepdims=True)
            probabilities = np.exp(distributions)
            probabilities /= probabilities.sum(axis=1, keepdims=True)
            distances = np.dot(probabilities, self.project).reshape(-1, 4) * stride

            if scores.shape[0] > 1000:
                top_indices = scores.max(axis=1).argsort()[::-1][:1000]
                scores = scores[top_indices]
                distances = distances[top_indices]
                anchors = anchors[top_indices]

            x1 = np.clip(anchors[:, 0] - distances[:, 0], 0, self.INPUT_SIZE[0])
            y1 = np.clip(anchors[:, 1] - distances[:, 1], 0, self.INPUT_SIZE[1])
            x2 = np.clip(anchors[:, 0] + distances[:, 2], 0, self.INPUT_SIZE[0])
            y2 = np.clip(anchors[:, 1] + distances[:, 3], 0, self.INPUT_SIZE[1])
            all_boxes.append(np.column_stack((x1, y1, x2, y2)))
            all_scores.append(scores)

        boxes_xyxy = np.concatenate(all_boxes, axis=0)
        scores = np.concatenate(all_scores, axis=0)
        class_ids = np.argmax(scores, axis=1)
        confidences = np.max(scores, axis=1)

        boxes_xywh = boxes_xyxy.copy()
        boxes_xywh[:, 2:4] -= boxes_xywh[:, 0:2]
        indices = cv2.dnn.NMSBoxes(
            boxes_xywh.tolist(),
            confidences.tolist(),
            self.confidence,
            self.iou,
        )
        if len(indices) == 0:
            return np.empty((0, 6), dtype=np.float32)

        indices = np.asarray(indices).reshape(-1)
        return np.column_stack(
            (boxes_xyxy[indices], confidences[indices], class_ids[indices])
        ).astype(np.float32)
