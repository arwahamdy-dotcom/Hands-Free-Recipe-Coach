# AI Agent Instructions — Hands-Free Recipe Coach

## 1. Project Goal
This repository is the reference snapshot of the Hands-Free Recipe Coach HCI project.
Read and understand the existing implementation before proposing or making changes.

## 2. Mandatory Collaboration Workflow
- Treat this GitHub repository as a read-only reference.
- Do not commit, push, merge, or modify the GitHub repository.
- Do not attempt to access or modify the user's local computer or VS Code workspace.
- Return all modifications as a ZIP archive or patch with the original relative paths preserved.
- Include a concise summary of changed files and exact replacement instructions.
- Do not return the entire project when only a few files changed.

## 3. Core HCI Requirement — Hands-Free Only
- The application must be operated without a keyboard or mouse.
- Do not add keyboard shortcuts, keyboard navigation, mouse-dependent controls, or keyboard/mouse accessibility workflows.
- Use the existing camera, gaze, and gesture interaction mechanisms.
- Do not introduce interactions that violate the hands-free requirement.

## 4. Change Policy
- Inspect the relevant code and existing architecture before editing.
- Make the smallest scoped change that solves the requested task.
- Preserve existing features, APIs, data formats, and user workflows.
- Do not rewrite working modules or replace the architecture unnecessarily.
- Do not remove functionality without explicit approval.
- Do not invent completed features or test results.

## 5. Project Entry Points
- `run.py`: main application launcher and test runner.
- `integration/`: camera worker, hub, face ID, ingredient detection, gaze, and integration modules.
- `gestures/`: gesture recognition, evaluation, and gesture tests.
- `web/`: browser interface and frontend scripts.
- `requirements.txt`: Python dependencies.
- `Start.command`: macOS launcher.
- `Start_Windows.bat`: Windows launcher.
- `TESTS.md`: testing instructions.
- `README.md`, `README_FEATURES.md`, and `START_HERE.md`: project documentation.

## 6. Environment
- Python 3.11 is required.
- Node.js is used for JavaScript tests when available.
- Do not commit virtual environments, caches, local databases, runtime logs, or generated session data.
- Model files are stored in the repository and should be reused rather than downloaded again unnecessarily.

## 7. Running and Testing
- macOS: `zsh Start.command`
- Windows: `Start_Windows.bat`
- Run the test suite: `python run.py test`
- Demo mode: `python run.py --demo`
- Check `TESTS.md` for details and hardware-dependent limitations.
- Report exactly which tests were run and which were not.
- Do not claim that camera, Bluetooth, or physical-device behavior was verified unless it was actually tested.

## 8. Model Files
Important model files include:
- `yolo11n.pt`
- `yolo11n-pose.pt`
- `integration/models/ingredients.pt`
- `integration/models/face_detection_yunet_2023mar.onnx`
- `integration/models/face_recognition_sface_2021dec.onnx`

Preserve their paths and loading behavior unless a change is explicitly required.

## 9. Required Delivery Format
For every requested code change, provide:
1. A ZIP or patch containing only the changed/new files.
2. A list of changed files and their destination paths.
3. A short explanation of the implementation.
4. Tests executed and their actual results.
5. Any manual steps or limitations.

Never claim that changes have been applied to the user's local project.
