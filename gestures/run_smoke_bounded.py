"""Run the team's unchanged assertions without retaining every simulated frame."""
import sys
from fake_camera import FakeWorld
import test_app_smoke

install = FakeWorld.install
def bounded_install(world):
    install(world)
    cv = sys.modules["cv2"]
    wait = cv.waitKey.side_effect
    def step(delay):
        result = wait(delay)
        cv.reset_mock()  # MagicMock call arguments otherwise keep all full-size arrays alive
        if result == ord("q"):
            raise KeyboardInterrupt  # current gesture_app exits on Ctrl+C, not keypresses
        return result
    cv.waitKey.side_effect = step

if __name__ == "__main__":
    FakeWorld.install = bounded_install
    test_app_smoke.main()
