---------------------- MODULE DraftPath ----------------------
VARIABLES stage, verifiedSource, checked
vars == <<stage, verifiedSource, checked>>
Init == /\ stage = "start" /\ verifiedSource \in BOOLEAN /\ checked = FALSE
Gate == /\ stage = "start"
        /\ stage' = IF verifiedSource THEN "yes" ELSE "no"
        /\ UNCHANGED <<verifiedSource, checked>>
Work == /\ stage = "yes" /\ stage' = "work"
        /\ UNCHANGED <<verifiedSource, checked>>
Check == /\ stage = "work" /\ stage' = "check"
         /\ checked' \in BOOLEAN /\ UNCHANGED verifiedSource
Finish == /\ stage = "check"
          /\ stage' = IF checked THEN "done" ELSE "failed"
          /\ UNCHANGED <<verifiedSource, checked>>
Stop == /\ stage \in {"done", "no", "failed"} /\ UNCHANGED vars
Conflict == /\ stage = "work" /\ stage' = "no"
        /\ checked' = FALSE /\ UNCHANGED verifiedSource
Next == Conflict \/ Gate \/ Work \/ Check \/ Finish \/ Stop
Prerequisite == stage \in {"yes", "work", "check", "done"} => verifiedSource
Completion == stage = "done" => (verifiedSource /\ checked)
NoFalseSuccess == stage = "failed" => ~checked
========================================================================
