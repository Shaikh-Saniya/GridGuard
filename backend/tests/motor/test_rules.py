from app.modules.motor.rules.r1_high_ambient import evaluate_r1
from app.modules.motor.rules.r2_high_load_high_ambient import evaluate_r2
from app.modules.motor.rules.r3_rise_rate import evaluate_r3
from app.modules.motor.rules.r4_excess_temp_normal_load import evaluate_r4
from app.modules.motor.rules.r5_slow_cooling import evaluate_r5
from app.modules.motor.rules.r6_abnormal_cycles import evaluate_r6
from app.modules.motor.rules.r7_cumulative_stress import evaluate_r7


def test_r1_critical_during_starting():
    result = evaluate_r1(46.0, None, "LIVE")
    assert result.status == "TRIGGERED"
    assert result.level == "Critical"
    assert result.reason_code == "THRESHOLD"


def test_r2_r4_levels_and_r5_state():
    assert evaluate_r2(42.0, 2100.0, 2000.0, "LIVE").level == "Critical"
    assert evaluate_r3(6.0, "LIVE").level == "Critical"
    assert evaluate_r4(9.0, True, True, "LIVE").level == "Critical"
    assert evaluate_r5("STARTING", 300.0, 175.0, "LIVE").reason_code == "SKIPPED_STATE"
    assert evaluate_r6(220, "LIVE").level == "Critical"
    assert evaluate_r7(2100.0, "LIVE").level == "Critical"
