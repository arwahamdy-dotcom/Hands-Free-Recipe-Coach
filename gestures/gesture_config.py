"""
gesture_config.py - every tunable number in ONE place.

All distances are in "hand sizes" (wrist to middle-finger base, about 9-10 cm
on a real hand), so the rules work at any distance from the camera.
When you port to the browser, copy this file as a plain JSON / JS object.
"""

# ----------------------------------------------------------------------
# Camera / MediaPipe (used by gesture_app.py only)
# ----------------------------------------------------------------------
CAMERA_INDEX = 0
FRAME_WIDTH = 960
FRAME_HEIGHT = 540
MIN_DETECTION_CONFIDENCE = 0.7
MIN_TRACKING_CONFIDENCE = 0.6

# ----------------------------------------------------------------------
# Context filter: gestures the current screen offers (set by hand for tests)
# "open_palm" is always on (it is the pause switch). Thumbs only work while
# a prompt asks, so put thumbs_up / thumbs_down in the set only then.
# ----------------------------------------------------------------------
DEFAULT_ALLOWED = {"point", "select", "swipe_left", "swipe_right", "circle"}
# Standalone hands-only test: no keys, so every gesture is allowed from the start
# (thumbs too). The website replaces this with the real per-screen list.
ALLOWED_ON_START = {"point", "select", "swipe_left", "swipe_right", "circle",
                    "thumbs_up", "thumbs_down"}
SHOW_DEBUG = True               # draw the debug numbers (no key to toggle them)
ALL_GESTURES = ["point", "select", "swipe_left", "swipe_right",
                "open_palm", "thumbs_up", "thumbs_down", "circle"]

# ----------------------------------------------------------------------
# Hand status (spec)
# ----------------------------------------------------------------------
HAND_LOST_CHIP_AFTER = 1.5      # seconds without a hand -> amber "Hand lost"
HAND_LOST_BANNER_AFTER = 10.0   # seconds without a hand -> banner

# ----------------------------------------------------------------------
# Finger "extended" test: tip must be this much farther from the wrist than
# the middle joint (PIP). Raise it if curled fingers are called extended.
# ----------------------------------------------------------------------
EXTEND_MARGIN = 1.10

# ----------------------------------------------------------------------
# Pinch and Hold
# ----------------------------------------------------------------------
PINCH_ON = 0.30                 # thumb-index distance (hand sizes) to start
PINCH_OFF = 0.45                # ...and to stop (hysteresis)
PINCH_MIN_REACH_START = 0.55    # index tip must be this far from its base (hand sizes)
PINCH_MIN_REACH_STAY = 0.40     # ...otherwise it is a FIST, not a pinch
PINCH_ARM_WINDOW = 0.5          # pinch only counts if Point was seen this recently
PINCH_FREEZE_LOOKBACK = 0.2     # pointer position is frozen to this far back
HOLD_NORMAL = 0.6               # seconds (spec)
HOLD_RISKY = 1.2                # seconds for Remove / Exit / Reset / Skip (spec)

# ----------------------------------------------------------------------
# Pointer
# ----------------------------------------------------------------------
ZONE = (0.20, 0.15, 0.80, 0.75)  # part of the camera image mapped to the screen
SMOOTHING = 0.40                 # 0 = frozen, 1 = no smoothing

# ----------------------------------------------------------------------
# Swipes
# ----------------------------------------------------------------------
SWIPE_WINDOW = 0.5          # the sweep must happen within this many seconds
SWIPE_MIN_DURATION = 0.12   # ignore instant jumps (tracking glitches)
SWIPE_DIST_HANDS = 2.5      # travel needed, in hand sizes (lower = easier)
MAX_VERTICAL_RATIO = 0.6    # up/down movement allowed relative to sideways
OPEN_FRACTION = 0.8         # share of the sweep during which the hand is open
SWIPE_COOLDOWN = 0.7        # seconds after any swipe (spec: 700 ms)
OPPOSITE_LOCK = 1.1         # opposite direction ignored this long (return stroke)
REJECT_LOG_GAP = 0.8        # do not spam the log with rejected attempts
MAX_JUMP_HANDS = 1.5        # one-frame jump bigger than this = tracking glitch

# ----------------------------------------------------------------------
# Thumbs up / down (estimates: check with the D debug numbers)
# ----------------------------------------------------------------------
HOLD_THUMB = 0.5            # seconds (spec)
THUMB_OUT_START = 0.40      # thumb tip distance from the index base to start
THUMB_OUT_STAY = 0.30       # ...and to keep going (hysteresis)
THUMB_VERT_START = 0.40     # thumb must point up/down by this much to start
THUMB_VERT_STAY = 0.25
THUMB_VERTICAL_RATIO = 1.2  # more vertical than sideways (start); 0.8 to stay
THUMB_CANCEL_LOG_MIN = 0.2  # only log a released thumb if held at least this

# ----------------------------------------------------------------------
# Open palm (pause / resume)
# ----------------------------------------------------------------------
HOLD_PAUSE = 0.7            # seconds of still palm to PAUSE (spec)
HOLD_RESUME = 1.0           # seconds of still palm to RESUME (spec)
PALM_WINDOW = 0.4           # stillness is judged over this many seconds
PALM_MIN_FILL = 0.2         # ...but needs at least this much history first
PALM_STILL_START = 0.20     # hand may wander this far to count as still
PALM_STILL_STAY = 0.30      # ...and this far once the hold has started
PALM_DRIFT_MAX = 0.08       # net movement between older/newer half of the window
PALM_UPRIGHT_MIN = 1.3      # fingers must point up (upright hand is ~2.0)
PALM_GRACE = 0.2            # a dropout shorter than this does not cancel the hold
PALM_RELEASE_GAP = 0.4      # palm must be gone this long before the next toggle
PALM_AFTER_SWIPE_LOCK = 1.5 # no palm start this long after any swipe attempt
PALM_CANCEL_LOG_MIN = 0.3   # only log a released palm if held at least this

# ----------------------------------------------------------------------
# Circle (index fingertip, DollarPy $P recognizer + geometry checks)
# A stroke starts when the fingertip speeds up and ends when it pauses.
# ----------------------------------------------------------------------
CIRCLE_SMOOTH = 0.5          # fingertip smoothing for stroke tracking
CIRCLE_SPEED_WINDOW = 0.15   # speed is measured over this many seconds
CIRCLE_START_SPEED = 1.0     # hand sizes / second: faster than this starts a stroke
CIRCLE_STOP_SPEED = 0.5      # slower than this ...
CIRCLE_END_PAUSE = 0.25      # ...for this long ends the stroke
CIRCLE_PRE_ROLL = 0.15       # seconds of movement kept from before the start
CIRCLE_POSE_GRACE = 0.15     # Point pose may flicker this long during a stroke
CIRCLE_MIN_TIME = 0.4        # stroke duration limits (seconds)
CIRCLE_MAX_TIME = 2.5
CIRCLE_MIN_DIAMETER = 0.4    # "small circle": hand sizes (longest side of the box)
CIRCLE_MAX_DIAMETER = 3.0
CIRCLE_MIN_ASPECT = 0.5      # shortest box side / longest side (roundness)
CIRCLE_MIN_TURN = 290        # degrees the path must turn (overshoot not counted)
CIRCLE_MAX_TURN = 460        # more than this = several loops, not one circle
CIRCLE_MIN_CONSISTENCY = 0.80  # |net turning| / total turning (rejects zigzags)
CIRCLE_MAX_GAP = 0.50        # gap between start and end / diameter
CIRCLE_MIN_SCORE = 0.76      # DollarPy score needed (0..1) - calibrated, see notes
CIRCLE_COOLDOWN = 1.0        # seconds after a fired circle
CIRCLE_IGNORE_BELOW_PATH = 0.8   # shorter strokes are ordinary pointer moves
CIRCLE_LOG_MIN_TURN = 150    # only log rejected strokes that turned this much
CIRCLE_RESAMPLE = 32         # points per stroke fed to DollarPy
USER_TEMPLATE_FILE = "circle_templates.json"   # your own recorded circles