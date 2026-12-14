"""Optional CPU face/embedding adapters. Imports occur only during local analysis."""


class Engine:
    def __init__(self, mode, paths, confidence=0.7):
        import cv2
        import numpy as np

        self.cv = cv2
        self.np = np
        self.mode = mode
        self.confidence = confidence
        if mode == "live":
            self.detector = cv2.FaceDetectorYN.create(
                paths["yunet"], "", (640, 640), confidence, 0.3, 5000
            )
            self.embedding = cv2.FaceRecognizerSF.create(paths["sface"], "")
        else:
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            self.detector = ort.InferenceSession(
                paths["anime-face"],
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            self.embedding = ort.InferenceSession(
                paths["ccip"], sess_options=options, providers=["CPUExecutionProvider"]
            )
            self.metric = ort.InferenceSession(
                paths["ccip-metric"],
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )

    def distance(self, a, b):
        np = self.np
        a = np.asarray(a, dtype=np.float32)
        b = np.asarray(b, dtype=np.float32)
        if self.mode == "live":
            return float(
                1
                - np.dot(a, b)
                / (max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-12))
            )
        result = self.metric.run(
            None, {self.metric.get_inputs()[0].name: np.stack([a, b])}
        )[0]
        return float(result[0, 1])

    def faces(self, image):
        cv = self.cv
        np = self.np
        if self.mode == "live":
            scale = min(1, 1280 / max(image.shape[:2]))
            detected = (
                cv.resize(
                    image,
                    (round(image.shape[1] * scale), round(image.shape[0] * scale)),
                )
                if scale < 1
                else image
            )
            self.detector.setInputSize((detected.shape[1], detected.shape[0]))
            _, rows = self.detector.detect(detected)
            result = []
            for row in [] if rows is None else rows:
                row = row.copy()
                row[:14] /= scale
                aligned = self.embedding.alignCrop(image, row)
                feature = self.embedding.feature(aligned).ravel()
                x, y, w, h = map(int, row[:4])
                crop = image[max(0, y) : max(0, y + h), max(0, x) : max(0, x + w)]
                if not crop.size:
                    continue
                result.append(
                    dict(
                        box=[x, y, x + w, y + h],
                        confidence=float(row[-1]),
                        feature=feature.tolist(),
                        crop=crop,
                    )
                )
            return result
        height, width = image.shape[:2]
        scale = min(640 / width, 640 / height)
        w, h = round(width * scale), round(height * scale)
        canvas = np.full((640, 640, 3), 114, np.uint8)
        left = (640 - w) // 2
        top = (640 - h) // 2
        canvas[top : top + h, left : left + w] = cv.resize(image, (w, h))
        tensor = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        raw = self.detector.run(None, {self.detector.get_inputs()[0].name: tensor})[0]
        rows = raw[0].T if raw.shape[1] < raw.shape[2] else raw[0]
        boxes = []
        scores = []
        for row in rows:
            score = float(row[4])
            if score < self.confidence:
                continue
            x, y, bw, bh = map(float, row[:4])
            x0 = max(0, int((x - bw / 2 - left) / scale))
            y0 = max(0, int((y - bh / 2 - top) / scale))
            x1 = min(width, int((x + bw / 2 - left) / scale))
            y1 = min(height, int((y + bh / 2 - top) / scale))
            if x1 > x0 and y1 > y0:
                boxes.append([x0, y0, x1 - x0, y1 - y0])
                scores.append(score)
        indices = cv.dnn.NMSBoxes(boxes, scores, self.confidence, 0.5)
        result = []
        from PIL import Image

        for i in np.asarray(indices).ravel():
            x, y, bw, bh = boxes[int(i)]
            crop = image[y : y + bh, x : x + bw]
            rgb = Image.fromarray(cv.cvtColor(crop, cv.COLOR_BGR2RGB)).resize(
                (384, 384), Image.Resampling.BILINEAR
            )
            data = np.asarray(rgb).transpose(2, 0, 1).astype(np.float32) / 255
            data = (
                data
                - np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)[
                    :, None, None
                ]
            ) / np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)[
                :, None, None
            ]
            feature = self.embedding.run(
                None, {self.embedding.get_inputs()[0].name: data[None]}
            )[0].ravel()
            result.append(
                dict(
                    box=[x, y, x + bw, y + bh],
                    confidence=scores[int(i)],
                    feature=feature.tolist(),
                    crop=crop,
                )
            )
        return result
