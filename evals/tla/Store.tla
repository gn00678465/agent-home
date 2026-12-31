------------------------------- MODULE Store -------------------------------
(* 幾個沒有 origin、資料夾同名的專案，對應到同一份紀錄。誰先 init 誰擁有它。
   對應程式：superagent.py 的檢查、sa/store.py other_owner、sa/commands.py cmd_init *)
EXTENDS Naturals, FiniteSets

CONSTANTS Projects, None,
          RecheckInLock   \* 取得鎖之後再確認一次紀錄屬於誰

VARIABLES owner,     \* config.json 的 project_root
          pc,        \* 每個專案手上的指令
          records    \* 哪些專案的資料寫進了這份紀錄

vars == <<owner, pc, records>>

TypeOK == owner \in Projects \cup {None} /\ pc \in [Projects -> {"idle", "init", "write"}] /\ records \subseteq Projects

Start == owner = None /\ pc = [p \in Projects |-> "idle"] /\ records = {}

Mine(p) == owner \in {None, p}

Check(p, op) ==
  /\ pc[p] = "idle" /\ Mine(p)
  /\ op = "write" => owner = p   \* 沒有 config.json 時，init 以外的指令會停下
  /\ pc' = [pc EXCEPT ![p] = op]
  /\ UNCHANGED <<owner, records>>

Act(p) ==
  /\ pc[p] /= "idle"
  /\ pc' = [pc EXCEPT ![p] = "idle"]
  /\ IF RecheckInLock /\ ~Mine(p)
       THEN UNCHANGED <<owner, records>>
       ELSE /\ owner' = IF pc[p] = "init" THEN p ELSE owner
            /\ records' = records \cup {p}

Next == \E p \in Projects : Act(p) \/ \E op \in {"init", "write"} : Check(p, op)

Spec == Start /\ [][Next]_vars

INV4_OneProjectPerStore == Cardinality(records) <= 1
============================================================================
