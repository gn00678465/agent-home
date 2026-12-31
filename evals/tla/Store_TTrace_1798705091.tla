---- MODULE Store_TTrace_1798705091 ----
EXTENDS Sequences, TLCExt, Toolbox, Store, Naturals, TLC, Store_TEConstants

_expression ==
    LET Store_TEExpression == INSTANCE Store_TEExpression
    IN Store_TEExpression!expression
----

_trace ==
    LET Store_TETrace == INSTANCE Store_TETrace
    IN Store_TETrace!trace
----

_inv ==
    ~(
        TLCGet("level") = Len(_TETrace)
        /\
        owner = (p2)
        /\
        pc = ((p1 :> "idle" @@ p2 :> "idle" @@ p3 :> "idle"))
        /\
        records = ({p1, p2})
    )
----

_init ==
    /\ owner = _TETrace[1].owner
    /\ pc = _TETrace[1].pc
    /\ records = _TETrace[1].records
----

_next ==
    /\ \E i,j \in DOMAIN _TETrace:
        /\ \/ /\ j = i + 1
              /\ i = TLCGet("level")
        /\ owner  = _TETrace[i].owner
        /\ owner' = _TETrace[j].owner
        /\ pc  = _TETrace[i].pc
        /\ pc' = _TETrace[j].pc
        /\ records  = _TETrace[i].records
        /\ records' = _TETrace[j].records

\* Uncomment the ASSUME below to write the states of the error trace
\* to the given file in Json format. Note that you can pass any tuple
\* to `JsonSerialize`. For example, a sub-sequence of _TETrace.
    \* ASSUME
    \*     LET J == INSTANCE Json
    \*         IN J!JsonSerialize("Store_TTrace_1798705091.json", _TETrace)

=============================================================================

 Note that you can extract this module `Store_TEExpression`
  to a dedicated file to reuse `expression` (the module in the 
  dedicated `Store_TEExpression.tla` file takes precedence 
  over the module `Store_TEExpression` below).

---- MODULE Store_TEExpression ----
EXTENDS Sequences, TLCExt, Toolbox, Store, Naturals, TLC, Store_TEConstants

expression == 
    [
        \* To hide variables of the `Store` spec from the error trace,
        \* remove the variables below.  The trace will be written in the order
        \* of the fields of this record.
        owner |-> owner
        ,pc |-> pc
        ,records |-> records
        
        \* Put additional constant-, state-, and action-level expressions here:
        \* ,_stateNumber |-> _TEPosition
        \* ,_ownerUnchanged |-> owner = owner'
        
        \* Format the `owner` variable as Json value.
        \* ,_ownerJson |->
        \*     LET J == INSTANCE Json
        \*     IN J!ToJson(owner)
        
        \* Lastly, you may build expressions over arbitrary sets of states by
        \* leveraging the _TETrace operator.  For example, this is how to
        \* count the number of times a spec variable changed up to the current
        \* state in the trace.
        \* ,_ownerModCount |->
        \*     LET F[s \in DOMAIN _TETrace] ==
        \*         IF s = 1 THEN 0
        \*         ELSE IF _TETrace[s].owner # _TETrace[s-1].owner
        \*             THEN 1 + F[s-1] ELSE F[s-1]
        \*     IN F[_TEPosition - 1]
    ]

=============================================================================



Parsing and semantic processing can take forever if the trace below is long.
 In this case, it is advised to uncomment the module below to deserialize the
 trace from a generated binary file.

\*
\*---- MODULE Store_TETrace ----
\*EXTENDS IOUtils, Store, TLC, Store_TEConstants
\*
\*trace == IODeserialize("Store_TTrace_1798705091.bin", TRUE)
\*
\*=============================================================================
\*

---- MODULE Store_TETrace ----
EXTENDS Store, TLC, Store_TEConstants

trace == 
    <<
    ([owner |-> None,pc |-> (p1 :> "idle" @@ p2 :> "idle" @@ p3 :> "idle"),records |-> {}]),
    ([owner |-> None,pc |-> (p1 :> "init" @@ p2 :> "idle" @@ p3 :> "idle"),records |-> {}]),
    ([owner |-> None,pc |-> (p1 :> "init" @@ p2 :> "init" @@ p3 :> "idle"),records |-> {}]),
    ([owner |-> p1,pc |-> (p1 :> "idle" @@ p2 :> "init" @@ p3 :> "idle"),records |-> {p1}]),
    ([owner |-> p2,pc |-> (p1 :> "idle" @@ p2 :> "idle" @@ p3 :> "idle"),records |-> {p1, p2}])
    >>
----


=============================================================================

---- MODULE Store_TEConstants ----
EXTENDS Store

CONSTANTS p1, p2, p3

=============================================================================

---- CONFIG Store_TTrace_1798705091 ----
CONSTANTS
    Projects = { p1 , p2 , p3 }
    None = None
    RecheckInLock = FALSE
    p3 = p3
    None = None
    p1 = p1
    p2 = p2

INVARIANT
    _inv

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
\* Generated on Thu Dec 31 16:18:12 CST 2026