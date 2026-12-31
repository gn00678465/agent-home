---- MODULE Teams_TTrace_1798704762 ----
EXTENDS Sequences, TLCExt, Teams_TEConstants, Toolbox, Teams, Naturals, TLC

_expression ==
    LET Teams_TEExpression == INSTANCE Teams_TEExpression
    IN Teams_TEExpression!expression
----

_trace ==
    LET Teams_TETrace == INSTANCE Teams_TETrace
    IN Teams_TETrace!trace
----

_prop ==
    ~<>[](
        head = (1)
        /\
        router = (a1)
        /\
        read = (0)
        /\
        pc = ((a0 :> "idle" @@ a1 :> "read"))
        /\
        takeovers = (1)
        /\
        told = ({<<1, a0>>})
        /\
        notified = (1)
        /\
        strayWrite = (FALSE)
        /\
        silentSwap = (FALSE)
        /\
        watching = (FALSE)
        /\
        pushes = ({})
        /\
        live = ({a1})
    )
----

_init ==
    /\ live = _TETrace[1].live
    /\ strayWrite = _TETrace[1].strayWrite
    /\ silentSwap = _TETrace[1].silentSwap
    /\ watching = _TETrace[1].watching
    /\ read = _TETrace[1].read
    /\ told = _TETrace[1].told
    /\ notified = _TETrace[1].notified
    /\ pc = _TETrace[1].pc
    /\ router = _TETrace[1].router
    /\ head = _TETrace[1].head
    /\ takeovers = _TETrace[1].takeovers
    /\ pushes = _TETrace[1].pushes
----

_next ==
    /\ \E i,j \in DOMAIN _TETrace:
        /\ \/ /\ j = i + 1
              /\ i = TLCGet("level")
        /\ live  = _TETrace[i].live
        /\ live' = _TETrace[j].live
        /\ strayWrite  = _TETrace[i].strayWrite
        /\ strayWrite' = _TETrace[j].strayWrite
        /\ silentSwap  = _TETrace[i].silentSwap
        /\ silentSwap' = _TETrace[j].silentSwap
        /\ watching  = _TETrace[i].watching
        /\ watching' = _TETrace[j].watching
        /\ read  = _TETrace[i].read
        /\ read' = _TETrace[j].read
        /\ told  = _TETrace[i].told
        /\ told' = _TETrace[j].told
        /\ notified  = _TETrace[i].notified
        /\ notified' = _TETrace[j].notified
        /\ pc  = _TETrace[i].pc
        /\ pc' = _TETrace[j].pc
        /\ router  = _TETrace[i].router
        /\ router' = _TETrace[j].router
        /\ head  = _TETrace[i].head
        /\ head' = _TETrace[j].head
        /\ takeovers  = _TETrace[i].takeovers
        /\ takeovers' = _TETrace[j].takeovers
        /\ pushes  = _TETrace[i].pushes
        /\ pushes' = _TETrace[j].pushes

\* Uncomment the ASSUME below to write the states of the error trace
\* to the given file in Json format. Note that you can pass any tuple
\* to `JsonSerialize`. For example, a sub-sequence of _TETrace.
    \* ASSUME
    \*     LET J == INSTANCE Json
    \*         IN J!JsonSerialize("Teams_TTrace_1798704762.json", _TETrace)

=============================================================================

 Note that you can extract this module `Teams_TEExpression`
  to a dedicated file to reuse `expression` (the module in the 
  dedicated `Teams_TEExpression.tla` file takes precedence 
  over the module `Teams_TEExpression` below).

---- MODULE Teams_TEExpression ----
EXTENDS Sequences, TLCExt, Teams_TEConstants, Toolbox, Teams, Naturals, TLC

expression == 
    [
        \* To hide variables of the `Teams` spec from the error trace,
        \* remove the variables below.  The trace will be written in the order
        \* of the fields of this record.
        live |-> live
        ,strayWrite |-> strayWrite
        ,silentSwap |-> silentSwap
        ,watching |-> watching
        ,read |-> read
        ,told |-> told
        ,notified |-> notified
        ,pc |-> pc
        ,router |-> router
        ,head |-> head
        ,takeovers |-> takeovers
        ,pushes |-> pushes
        
        \* Put additional constant-, state-, and action-level expressions here:
        \* ,_stateNumber |-> _TEPosition
        \* ,_liveUnchanged |-> live = live'
        
        \* Format the `live` variable as Json value.
        \* ,_liveJson |->
        \*     LET J == INSTANCE Json
        \*     IN J!ToJson(live)
        
        \* Lastly, you may build expressions over arbitrary sets of states by
        \* leveraging the _TETrace operator.  For example, this is how to
        \* count the number of times a spec variable changed up to the current
        \* state in the trace.
        \* ,_liveModCount |->
        \*     LET F[s \in DOMAIN _TETrace] ==
        \*         IF s = 1 THEN 0
        \*         ELSE IF _TETrace[s].live # _TETrace[s-1].live
        \*             THEN 1 + F[s-1] ELSE F[s-1]
        \*     IN F[_TEPosition - 1]
    ]

=============================================================================



Parsing and semantic processing can take forever if the trace below is long.
 In this case, it is advised to uncomment the module below to deserialize the
 trace from a generated binary file.

\*
\*---- MODULE Teams_TETrace ----
\*EXTENDS IOUtils, Teams_TEConstants, Teams, TLC
\*
\*trace == IODeserialize("Teams_TTrace_1798704762.bin", TRUE)
\*
\*=============================================================================
\*

---- MODULE Teams_TETrace ----
EXTENDS Teams_TEConstants, Teams, TLC

trace == 
    <<
    ([head |-> 0,router |-> None,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "idle"),takeovers |-> 0,told |-> {},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {},live |-> {a0, a1}]),
    ([head |-> 0,router |-> a0,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "idle"),takeovers |-> 0,told |-> {},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {},live |-> {a0, a1}]),
    ([head |-> 1,router |-> a0,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "idle"),takeovers |-> 0,told |-> {},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {[seq |-> 1, to |-> a0, step |-> "send", by |-> "post"]},live |-> {a0, a1}]),
    ([head |-> 1,router |-> a1,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "idle"),takeovers |-> 1,told |-> {},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {[seq |-> 1, to |-> a0, step |-> "send", by |-> "post"]},live |-> {a0, a1}]),
    ([head |-> 1,router |-> a1,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "read"),takeovers |-> 1,told |-> {},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {[seq |-> 1, to |-> a0, step |-> "send", by |-> "post"]},live |-> {a0, a1}]),
    ([head |-> 1,router |-> a1,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "read"),takeovers |-> 1,told |-> {<<1, a0>>},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {[seq |-> 1, to |-> a0, step |-> "mark", by |-> "post"]},live |-> {a0, a1}]),
    ([head |-> 1,router |-> a1,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "read"),takeovers |-> 1,told |-> {<<1, a0>>},notified |-> 0,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {[seq |-> 1, to |-> a0, step |-> "mark", by |-> "post"]},live |-> {a1}]),
    ([head |-> 1,router |-> a1,read |-> 0,pc |-> (a0 :> "idle" @@ a1 :> "read"),takeovers |-> 1,told |-> {<<1, a0>>},notified |-> 1,strayWrite |-> FALSE,silentSwap |-> FALSE,watching |-> FALSE,pushes |-> {},live |-> {a1}])
    >>
----


=============================================================================

---- MODULE Teams_TEConstants ----
EXTENDS Teams

CONSTANTS a0, a1

=============================================================================

---- CONFIG Teams_TTrace_1798704762 ----
CONSTANTS
    Agents = { a0 , a1 }
    None = None
    MaxPosts = 1
    MaxTakeovers = 1
    RecheckInLock = TRUE
    ResetNotified = FALSE
    MarkSameRouter = FALSE
    None = None
    a1 = a1
    a0 = a0

PROPERTY
    _prop

CHECK_DEADLOCK
    \* CHECK_DEADLOCK off because of PROPERTY or INVARIANT above.
    FALSE

INIT
    _init

NEXT
    _next

CONSTANT
    _TETrace <- _trace

ALIAS
    _expression
=============================================================================
\* Generated on Thu Dec 31 16:12:45 CST 2026