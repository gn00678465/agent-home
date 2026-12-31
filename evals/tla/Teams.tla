------------------------------- MODULE Teams -------------------------------
(* 一個專案的紀錄，加上幾位想當 Coordinator 的 agent。
   每個動作是程式裡的一段：持鎖的一段，或鎖外的一次外部動作。
   對應程式：
     Init, Takeover   sa/commands.py cmd_init
     Check, Act       superagent.py main 的檢查，與指令第一次取得鎖
     Post, WatchPush  sa/board.py post_message、sa/watch.py 補推
     Deliver, Mark    notify（鎖外）與寫回 last_notified_seq（鎖內）
   三個開關是修正；設成 FALSE 就是修正前的程式。 *)
EXTENDS Naturals, FiniteSets

CONSTANTS Agents, None, MaxPosts, MaxTakeovers,
          RecheckInLock,   \* 取得鎖之後再確認一次身分
          ResetNotified,   \* 換人時，通知進度退回已讀進度
          MarkSameRouter   \* 推送期間換了人，就不記成已通知

VARIABLES router,     \* 登記的 Coordinator
          live,       \* terminal 還在的 agent
          head, read, notified,
          pc,         \* 每位 agent 手上的指令："idle"，或檢查通過後的 "read" / "write"
          pushes,     \* 進行中的推送
          watching,   \* watch 一次只推一則
          told,       \* <<留言, agent>>：確實送到過
          takeovers,
          strayWrite, silentSwap   \* 記錄違規是否發生過

vars == <<router, live, head, read, notified, pc, pushes, watching, told, takeovers, strayWrite, silentSwap>>

Max(a, b) == IF a > b THEN a ELSE b
Push == [seq: 1..MaxPosts, to: Agents, step: {"send", "mark"}, by: {"post", "watch"}]

TypeOK ==
  /\ router \in Agents \cup {None}
  /\ live \subseteq Agents
  /\ head \in 0..MaxPosts /\ read \in 0..head /\ notified \in 0..head
  /\ pc \in [Agents -> {"idle", "read", "write"}]
  /\ pushes \subseteq Push
  /\ watching \in BOOLEAN
  /\ told \subseteq (1..MaxPosts) \X Agents

Start ==
  /\ router = None /\ live = Agents
  /\ head = 0 /\ read = 0 /\ notified = 0
  /\ pc = [a \in Agents |-> "idle"]
  /\ pushes = {} /\ watching = FALSE /\ told = {}
  /\ takeovers = 0 /\ strayWrite = FALSE /\ silentSwap = FALSE

Register(a) ==
  /\ router' = a
  /\ notified' = IF ResetNotified /\ router /= a THEN read ELSE notified

(* init：沒有人、就是自己，或原本那位已離線，才不用 --takeover *)
Init(a) ==
  /\ a \in live /\ pc[a] = "idle" /\ router /= a
  /\ router = None \/ router \notin live
  /\ Register(a)
  /\ silentSwap' = (silentSwap \/ (router /= None /\ router \in live))
  /\ UNCHANGED <<live, head, read, pc, pushes, watching, told, takeovers, strayWrite>>

Takeover(a) ==
  /\ a \in live /\ pc[a] = "idle" /\ router /= a
  /\ router \in live /\ takeovers < MaxTakeovers
  /\ Register(a) /\ takeovers' = takeovers + 1
  /\ UNCHANGED <<live, head, read, pc, pushes, watching, told, strayWrite, silentSwap>>

(* 下指令：先在鎖外檢查，之後才取得鎖 *)
Check(a, op) ==
  /\ a \in live /\ pc[a] = "idle" /\ router = a
  /\ pc' = [pc EXCEPT ![a] = op]
  /\ UNCHANGED <<router, live, head, read, notified, pushes, watching, told, takeovers, strayWrite, silentSwap>>

Act(a) ==
  /\ pc[a] /= "idle"
  /\ pc' = [pc EXCEPT ![a] = "idle"]
  /\ IF RecheckInLock /\ router /= a
       THEN UNCHANGED <<read, strayWrite>>
       ELSE /\ read' = IF pc[a] = "read" THEN head ELSE read
            /\ strayWrite' = (strayWrite \/ router /= a)
  /\ UNCHANGED <<router, live, head, notified, pushes, watching, told, takeovers, silentSwap>>

Crash(a) ==
  /\ a \in live /\ live' = live \ {a}
  /\ pc' = [pc EXCEPT ![a] = "idle"]
  /\ UNCHANGED <<router, head, read, notified, pushes, watching, told, takeovers, strayWrite, silentSwap>>

(* 成員留言：鎖內寫入並讀出收件的 terminal，鎖外才推送 *)
Post ==
  /\ router /= None /\ head < MaxPosts
  /\ head' = head + 1
  /\ pushes' = pushes \cup {[seq |-> head + 1, to |-> router, step |-> "send", by |-> "post"]}
  /\ UNCHANGED <<router, live, read, notified, pc, watching, told, takeovers, strayWrite, silentSwap>>

WatchPush ==
  /\ router /= None /\ ~watching /\ head > Max(read, notified)
  /\ watching' = TRUE
  /\ pushes' = pushes \cup {[seq |-> head, to |-> router, step |-> "send", by |-> "watch"]}
  /\ UNCHANGED <<router, live, head, read, notified, pc, told, takeovers, strayWrite, silentSwap>>

Finish(p) == watching' = IF p.by = "watch" THEN FALSE ELSE watching

(* 一則通知會附上未讀數量，所以也涵蓋更早的留言 *)
Deliver(p) ==
  /\ p \in pushes /\ p.step = "send" /\ p.to \in live
  /\ told' = told \cup ((1..p.seq) \X {p.to})
  /\ pushes' = (pushes \ {p}) \cup {[p EXCEPT !.step = "mark"]}
  /\ UNCHANGED <<router, live, head, read, notified, pc, watching, takeovers, strayWrite, silentSwap>>

(* 對方在忙或已離線，沒有送到。成員那次不重試，留給 watch *)
Fail(p) ==
  /\ p \in pushes /\ p.step = "send" /\ (p.by = "post" \/ p.to \notin live)
  /\ pushes' = pushes \ {p} /\ Finish(p)
  /\ UNCHANGED <<router, live, head, read, notified, pc, told, takeovers, strayWrite, silentSwap>>

Mark(p) ==
  /\ p \in pushes /\ p.step = "mark"
  /\ pushes' = pushes \ {p} /\ Finish(p)
  /\ notified' = IF MarkSameRouter /\ router /= p.to THEN notified ELSE Max(notified, p.seq)
  /\ UNCHANGED <<router, live, head, read, pc, told, takeovers, strayWrite, silentSwap>>

Next ==
  \/ \E a \in Agents : Init(a) \/ Takeover(a) \/ Act(a) \/ Crash(a) \/ \E op \in {"read", "write"} : Check(a, op)
  \/ Post \/ WatchPush
  \/ \E p \in pushes : Deliver(p) \/ Fail(p) \/ Mark(p)

(* 只要求程式自己會做的事一定會發生。沒有要求有人下指令、接手或讀留言 *)
Fairness ==
  /\ WF_vars(WatchPush)
  /\ WF_vars(\E p \in pushes : Mark(p))
  /\ WF_vars(\E p \in pushes : Deliver(p))
  /\ WF_vars(\E p \in pushes : p.to \notin live /\ Fail(p))

Spec == Start /\ [][Next]_vars /\ Fairness

---------------------------------------------------------------------------
(* 不變量。編號與 tests/test_teams_pbt.py 相同 *)

INV1_OnlyTheRecordedCoordinatorWrites == ~strayWrite
INV2_NoSilentTakeover == ~silentSwap
(* 記成「已通知」的未讀留言，現在這位 Coordinator 一定真的收到過 *)
INV3_NotifiedMeansToldToThisCoordinator ==
  router /= None => \A s \in (read + 1)..notified : <<s, router>> \in told

(* 每則留言最後都會被讀，或送到當時的 Coordinator；除非登記的那位離線而沒有人接手 *)
LIVE_EveryPostReachesTheCoordinator ==
  \A s \in 1..MaxPosts :
    (head >= s) ~> (read >= s \/ router \notin live \/ <<s, router>> \in told)
============================================================================
