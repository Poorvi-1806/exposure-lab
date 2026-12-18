# Face models (pretrained, not trained by this project)

| File | Model | Source | Licence | SHA-256 |
|---|---|---|---|---|
| face_detection_yunet_2023mar.onnx | YuNet face detector (box + 5 landmarks) | github.com/opencv/opencv_zoo, models/face_detection_yunet | MIT (LICENSE-YuNet-MIT.txt) | 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 |
| face_recognition_sface_2021dec.onnx | SFace recogniser (MobileFaceNet, 128-d embedding) | github.com/opencv/opencv_zoo, models/face_recognition_sface | Apache-2.0 (LICENSE-SFace-Apache-2.0.txt) | 0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 |

Re-download: `python -m ml.download_face_models` (checks these hashes).
