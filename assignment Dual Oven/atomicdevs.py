"""
Atomic models for the production line.

Generator and Sink are provided. Do not edit them.
Implement Queue, Machine, Oven, Combiner, and RepairPool.

Wrap every output value in a one-element list. If an input is still a list,
unwrap it with unwrap().

PyPDEVS Classic DEVS fires one atomic model at a time. If another model is
selected first and sends an input, only extTransition runs. Subtract the
elapsed time from a time advance that is still in the future. If the internal
event was already due, leave a time advance of 0 so it still happens.
"""

from enum import Enum
import random

from pypdevs.DEVS import AtomicDEVS

from environment import INF, Workpiece, unwrap
from environment import INF, ProductC, Workpiece, unwrap

class RepairPolicy(Enum):
    FIFO = "fifo"
    PRIORITY = "priority"


# Stations that can break. FIFO uses this order only to break ties between
# requests that arrive at the same simulation time.
FIFO_TIE = ("ovenA", "ovenB", "processA", "processB", "combiner")

# Priority always serves in this order, including requests that are already waiting.
PRIORITY = ("ovenA", "ovenB", "combiner", "processA", "processB")


def normalize_policy(policy):
    if isinstance(policy, RepairPolicy):
        return policy
    if isinstance(policy, str):
        key = policy.strip().lower()
        if key == "fifo":
            return RepairPolicy.FIFO
        if key == "priority":
            return RepairPolicy.PRIORITY
    raise ValueError(f"repair policy must be FIFO or priority, got {policy!r}")


def default_conf(model, inputs):
    """Internal transition first, then the external transition at the same instant."""
    model.intTransition()
    model.elapsed = 0.0
    model.extTransition(inputs)
    return model.state


def station_statistics(state, simulation_time):
    """
    Counters read by the runner.

    Add elapsed simulated time onto time_working, time_waiting, or
    time_repairing in the transition functions. This helper only reads them.
    It recognises the phases "working", "waiting_for_repair", and "repairing"
    for the interval that is still open at simulation_time.
    """
    extra = max(0.0, simulation_time - state.current_time)
    working = state.time_working
    waiting = state.time_waiting
    repairing = state.time_repairing
    if state.phase == "working":
        working += extra
    elif state.phase == "waiting_for_repair":
        waiting += extra
    elif state.phase == "repairing":
        repairing += extra
    span = simulation_time if simulation_time > 0.0 else 1.0
    return {
        "time_working": working,
        "time_waiting": waiting,
        "time_repairing": repairing,
        "num_breakdowns": state.num_breakdowns,
        "num_completed": state.num_completed,
        "utilization": (working + waiting + repairing) / span,
    }


### PROVIDED: Generator and Sink — do not edit these two models ###


class GeneratorState:
    def __init__(self, seed):
        self.current_time = 0.0
        self.sigma = INF
        self.next_product = None
        self.count = 0
        self.rng = random.Random(seed)

    def __repr__(self):
        return f"GeneratorState(t={self.current_time:.3f}, next={self.next_product})"


class Generator(AtomicDEVS):
    """
    Emits workpieces of one kind forever. Interarrival times are exponential
    with rate lambd (workpieces per second).
    """

    def __init__(self, name, kind, seed=0, lambd=1.0 / 600.0):
        super().__init__(name)
        if kind not in ("A", "B"):
            raise ValueError(f"Generator kind must be 'A' or 'B', got {kind!r}")
        if lambd <= 0:
            raise ValueError("lambd must be positive")
        self.kind = kind
        self.lambd = lambd
        self.out_part = self.addOutPort("out_part")
        self.state = GeneratorState(seed)
        self._schedule()

    def _schedule(self):
        delay = self.state.rng.expovariate(self.lambd)
        self.state.sigma = delay
        self.state.next_product = Workpiece(
            self.kind,
            self.state.current_time + delay,
            f"{self.kind}{self.state.count}",
        )
        self.state.count += 1

    def extTransition(self, inputs):
        return self.state

    def timeAdvance(self):
        return self.state.sigma

    def outputFnc(self):
        return {self.out_part: [self.state.next_product]}

    def intTransition(self):
        self.state.current_time += self.state.sigma
        self._schedule()
        return self.state

    def confTransition(self, inputs):
        return default_conf(self, inputs)


class SinkState:
    def __init__(self, target_num):
        self.products = []
        self.current_time = 0.0
        self.target_num = target_num
        self.level = 0
        self.phase = "idle"
        self.sigma = INF

    def __repr__(self):
        return (
            f"SinkState(n={len(self.products)}/{self.target_num}, "
            f"level={self.level}, phase={self.phase})"
        )


class Sink(AtomicDEVS):
    """
    Pulls finished products from queue 7 and stops after target_num units of C.

    Like a machine, it requests a product only when it is idle and queue 7 is
    non-empty. Flow time is the ship time minus the average of the two
    component emission times.
    """

    def __init__(self, target_num=500):
        super().__init__("Sink")
        if target_num < 1:
            raise ValueError("target_num must be at least 1")
        self.state = SinkState(target_num)
        self.in_level = self.addInPort("in_level")
        self.in_part = self.addInPort("in_part")
        self.out_request = self.addOutPort("out_request")

    def _need_more(self):
        return len(self.state.products) < self.state.target_num

    def _maybe_request(self):
        if self.state.phase == "idle" and self._need_more() and self.state.level > 0:
            self.state.phase = "request"
            self.state.sigma = 0.0

    def extTransition(self, inputs):
        self.state.current_time += self.elapsed
        if self.state.sigma < INF:
            self.state.sigma = max(0.0, self.state.sigma - self.elapsed)

        if self.in_level in inputs:
            self.state.level = unwrap(inputs[self.in_level])

        product = unwrap(inputs[self.in_part]) if self.in_part in inputs else None
        if product is not None:
            ship_time = self.state.current_time
            product.flow_time = ship_time - (
                product.part_a.arrival_time + product.part_b.arrival_time
            ) / 2.0
            self.state.products.append(product)
            if self._need_more():
                self.state.phase = "idle"
                self.state.sigma = INF
            else:
                self.state.phase = "done"
                self.state.sigma = INF

        self._maybe_request()
        return self.state

    def timeAdvance(self):
        return self.state.sigma

    def outputFnc(self):
        if self.state.phase == "request":
            return {self.out_request: ["request"]}
        return {}

    def intTransition(self):
        self.state.current_time += self.state.sigma
        self.state.phase = "idle"
        self.state.sigma = INF
        return self.state

    def confTransition(self, inputs):
        return default_conf(self, inputs)

    def termination_condition(self):
        return len(self.state.products) >= self.state.target_num


### END PROVIDED — implement Queue, Machine, Oven, Combiner, RepairPool below ###


class QueueState:
    def __init__(self):
        self.parts = []
        self.pending = False
        self.phase = "announce"
        self.sigma = 0.0
        self.current_time = 0.0
        # Area under the length-versus-time curve. Update it when simulated time advances.
        self.total_area = 0.0

    def __repr__(self):
        return f"QueueState(n={len(self.parts)}, pending={self.pending}, phase={self.phase})"


class Queue(AtomicDEVS):
    """
    Unbounded FIFO queue.

    Announce out_level once at the start (the initial length is 0) and again
    whenever the length changes. Remember at most one downstream request.
    When a request is waiting and the queue is non-empty, serve the head with
    time advance 0. That output carries the head on out_part and the length
    after the departure on out_level.
    """

    def __init__(self, name):
        super().__init__(name)
        self.in_part = self.addInPort("in_part")
        self.in_request = self.addInPort("in_request")
        self.out_part = self.addOutPort("out_part")
        self.out_level = self.addOutPort("out_level")
        self.state = QueueState()

    def extTransition(self, inputs):
        s=self.state
        # Update the area under the length-versus-time curve. This is used to compute
        # the average length of the queue at the end of the simulation.
        # how many parts were waiting and for how long...
        s.total_area= s.total_area + len(s.parts) * self.elapsed
        s.current_time += self.elapsed #model's own clock 

        # shrink the timer by the time that has passed
        # for example, if a job was started at t=0, and sigma was set as 300, then at t=100, 
        # another input arrives, the elapsed time is 100, so, we will have to minus that elapsed time 
        # from the sigma, so the earlier part finishes on time at t=300
        if s.sigma < INF:
            s.sigma = max(0.0, s.sigma - self.elapsed) # the result must never go zero, we cannot time travel haha

        changed = False
        # input received from the upstream station, add it to the queue
        if self.in_part in inputs:
            part = unwrap(inputs[self.in_part])
            s.parts.append(part)
            changed = True
        # request received from the downstream station, remember it
        
        if self.in_request in inputs:
            s.pending = True

        # if there is a request and the queue is not empty, serve the head
        if s.pending and s.parts: 
            s.phase = "serve"
            s.sigma = 0.0

        # if there is a change in the queue, announce the new length
        elif changed or (s.phase=="announce" ): 
            s.phase = "announce"
            s.sigma = 0.0

        else: # no change, no request, stay idle
            s.phase = "idle"
            s.sigma = INF   

        return self.state
        #raise NotImplementedError("TODO: Queue.extTransition")

    def timeAdvance(self):
        return self.state.sigma
        #raise NotImplementedError("TODO: Queue.timeAdvance")

    def outputFnc(self): # may only read the state, but never change it 
        s=self.state
        # if the state is serve, we output the head of the queue and length of the queue after removing that head
        if s.phase == "serve":
            return {self.out_part: [s.parts[0]], self.out_level: [len(s.parts)-1]}

        #if it is just announce, then we output the length of the queue
        elif s.phase == "announce":
            return {self.out_level: [len(s.parts)]}
        return {}
        #raise NotImplementedError("TODO: Queue.outputFnc")

    def intTransition(self):

        s=self.state
        # total_area is the area under the length-versus-time curve. Update it when simulated time advances.
        s.total_area= s.total_area + len(s.parts) * s.sigma
        s.current_time += s.sigma

        #actually pop takes place through intTransition, so we pop the head of the queue here if we are in serve phase
        if s.phase == "serve":
            s.parts.pop(0)
            s.pending = False
        #after serving, nothing more is planned
        s.phase="idle"
        s.sigma=INF
        return self.state
        #raise NotImplementedError("TODO: Queue.intTransition")

    def confTransition(self, inputs):
        return default_conf(self, inputs)

    def get_average_length(self, simulation_time):
        if simulation_time <= 0.0:
            return 0.0
        extra = max(0.0, simulation_time - self.state.current_time) * len(self.state.parts)
        return (self.state.total_area + extra) / simulation_time


class MachineState:
    def __init__(self, seed):
        self.phase = "idle"
        self.sigma = INF
        self.current_time = 0.0
        self.held = None
        self.level = 0
        self.rng = random.Random(seed)
        self.time_working = 0.0
        self.time_waiting = 0.0
        self.time_repairing = 0.0
        self.num_breakdowns = 0
        self.num_completed = 0
        self.will_break=False

    def __repr__(self):
        return f"MachineState(phase={self.phase}, held={self.held}, level={self.level})"


class Machine(AtomicDEVS):
    """
    Capacity-1 process machine.

    Request a part only when idle and the upstream level is positive.
    At the start of every attempt, sample a time-to-breakdown from
    state.rng.expovariate(break_rate). A shorter time than proc_time fails
    the attempt: the workpiece stays, and the machine asks the repair pool
    for a repairman. After the repair, start a new attempt from scratch.
    A rate of 0 never breaks. Send the finished workpiece on out_part; the
    machine does not wait for space downstream.
    """

    def __init__(self, name, machine_id, proc_time, repair_time, break_rate, seed):
        super().__init__(name)
        self.machine_id = machine_id
        self.proc_time = proc_time
        self.repair_time = repair_time
        self.break_rate = break_rate
        self.in_level = self.addInPort("in_level")
        self.in_part = self.addInPort("in_part ")
        self.in_repair = self.addInPort("in_repair")
        self.out_request = self.addOutPort("out_request")
        self.out_part = self.addOutPort("out_part")
        self.out_repair_request = self.addOutPort("out_repair_request")
        self.out_repair_release = self.addOutPort("out_repair_release")
        self.state = MachineState(seed)

    def extTransition(self, inputs):
        s=self.state
        # time tracking as mentioned in the assignment... 
        if s.phase == "repairing":
            s.time_repairing += self.elapsed
        elif s.phase == "working":
            s.time_working += self.elapsed
        elif s.phase == "waiting_for_repair":
            s.time_waiting += self.elapsed

        # current time of the model's own clock
        s.current_time += self.elapsed

        #same as queue, shrink the timer by the time that has passed
        if s.sigma < INF:
            s.sigma = max(0.0, s.sigma - self.elapsed)

        # if upstreasm queue has parts, update...
        if self.in_level in inputs:
            s.level = unwrap(inputs[self.in_level])
                

        # if upstream queue has a part...
        if self.in_part in inputs:
            part = unwrap(inputs[self.in_part])
            s.held = part

            s.phase = "working"

            # if the machine is not supposed to break, then we defined a state variable will_break to False, and set the sigma to proc_time
            if self.break_rate <= 0.0:
                s.will_break = False
                s.sigma = self.proc_time
            else:
                # if the machine breaks, then what to do..
                # generates random time till the machine breaks again.
                time_to_break = s.rng.expovariate(self.break_rate)
                if time_to_break < self.proc_time:
                    s.will_break = True
                    s.sigma = time_to_break
                else:
                    s.will_break = False
                    s.sigma = self.proc_time

            
        # if the machine is being repaired, then we set the phase to repairing.
        if self.in_repair in inputs:
            s.phase = "repairing"
            s.sigma = self.repair_time
            
        #if the machine is idle and has parts in the updtream queue, then we request those parts. 
        if s.phase == "idle" and s.level > 0:
            s.phase = "request"
            s.sigma = 0.0
            

        return self.state
        
        #raise NotImplementedError("TODO: Machine.extTransition")

    def timeAdvance(self):
        return self.state.sigma
        #raise NotImplementedError("TODO: Machine.timeAdvance")

    def outputFnc(self): # can only read the state, but never change it
        s=self.state
        # we send request to the upstream_queue
        if s.phase == "request":
            return {self.out_request: ["request"]}
        # is machine is working and it will break, we send repair request 
        elif s.phase == "working" :
            if s.will_break:
                return {self.out_repair_request: [self.machine_id]}
            # otherwise we return the part
            return {self.out_part: [s.held]}
            
        elif s.phase == "repairing":
            return {self.out_repair_release: [self.machine_id]}
        
    
        return {}
        #raise NotImplementedError("TODO: Machine.outputFnc")

    def intTransition(self):

        
        s=self.state
        #model's own clock
        s.current_time += s.sigma

        # if machine is working, make the time time working equal to sigma,
        # if the machine breaks while working, the phase changes and sigma becomes infinite
        # increase the counter to the number of breakdowns
        if s.phase == "working":
            s.time_working += s.sigma
            if s.will_break:
                s.phase="waiting_for_repair"
                s.sigma=INF
                s.num_breakdowns += 1
            else:
                # increase the counter to number of parts completed 
                # an if loop to check,if upstream has parts , then set the phase to request  at  0 ta, 
                # #otherwise its idle and waiting for part
                if s.level>0:
                    s.phase="request"
                    s.sigma=0.0
                else:
                    s.phase="idle"
                    s.sigma=INF
                s.num_completed += 1
                s.held=None

        elif s.phase == "repairing":
            s.time_repairing += s.sigma
            s.phase="working"
            if self.break_rate <= 0.0:
                s.will_break = False
                s.sigma = self.proc_time
            else:
                time_to_break = s.rng.expovariate(self.break_rate)
                if time_to_break < self.proc_time:
                    s.will_break = True
                    s.sigma = time_to_break
                else:
                    s.will_break = False
                    s.sigma = self.proc_time

        elif s.phase == "request":
            s.phase="waiting_part"
            s.sigma=INF
        return self.state
        #raise NotImplementedError("TODO: Machine.intTransition")

    def confTransition(self, inputs):
        return default_conf(self, inputs)

    def get_statistics(self, simulation_time):
        return station_statistics(self.state, simulation_time)


class OvenState:
    def __init__(self, seed):
        self.phase = "idle"
        self.sigma = INF
        self.current_time = 0.0
        self.held = None
        self.level_a = 0
        self.level_b = 0
        self.preference = "A"
        self.rng = random.Random(seed)
        self.time_working = 0.0
        self.time_waiting = 0.0
        self.time_repairing = 0.0
        self.num_breakdowns = 0
        self.num_completed = 0
        self.requested=None
        self.will_break=False

    def __repr__(self):
        return (
            f"OvenState(phase={self.phase}, held={self.held}, "
            f"prefer={self.preference}, levels=({self.level_a}, {self.level_b}))"
        )


class Oven(AtomicDEVS):
    """
    Shared oven. Preference starts at A.

    Load the preferred type when its queue is non-empty. If that queue is
    empty and the other is not, load the other type and leave the preference
    unchanged. Flip the preference only when the preferred type is loaded.
    Heated A leaves on out_part_a and heated B on out_part_b.
    Breakdowns and repairs follow the same rules as Machine.
    """

    def __init__(self, proc_time, repair_time, break_rate, seed):
        super().__init__("Oven")
        self.machine_id = "oven"
        self.proc_time = proc_time
        self.repair_time = repair_time
        self.break_rate = break_rate
        self.in_level_a = self.addInPort("in_level_a")
        self.in_level_b = self.addInPort("in_level_b")
        self.in_part_a = self.addInPort("in_part_a")
        self.in_part_b = self.addInPort("in_part_b")
        self.in_repair = self.addInPort("in_repair")
        self.out_request_a = self.addOutPort("out_request_a")
        self.out_request_b = self.addOutPort("out_request_b")
        self.out_part_a = self.addOutPort("out_part_a")
        self.out_part_b = self.addOutPort("out_part_b")
        self.out_repair_request = self.addOutPort("out_repair_request")
        self.out_repair_release = self.addOutPort("out_repair_release")
        self.state = OvenState(seed)


    def extTransition(self, inputs):
        s=self.state

        # should track the same statistics as machine
        s.current_time += self.elapsed
        if s.phase == "working":
            s.time_working +=self.elapsed
        elif s.phase == "waiting_for_repair":
            s.time_waiting += self.elapsed
        elif s.phase == "repairing":
            s.time_repairing += self.elapsed

        
        if s.sigma < INF:
            s.sigma = max(0.0, s.sigma - self.elapsed)

        #check level/length from queue 1 and 2
        # Oven needs to know this to know which queue has how many parts available. 
        if self.in_level_a in inputs:
            s.level_a = unwrap(inputs[self.in_level_a])
        if self.in_level_b in inputs:
            s.level_b = unwrap(inputs[self.in_level_b])

        Part=None # no part in the starting 

        #is part of A arrives from Queue 1
        if self.in_part_a in inputs:
            Part = unwrap(inputs[self.in_part_a])

        # if part of B arrives from Queue 2
        if self.in_part_b in inputs:
            Part = unwrap(inputs[self.in_part_b])

        #if the overn holds a part, then...
        if Part is not None:
            s.held = Part

            # if the type just loaded is the preferred one, the preference changes to B 
            if Part.kind == s.preference:
                # is kind is aame as preference, set the preference to B , otherwise remain it A
                s.preference = "B" if s.preference == "A" else "A"
            s.phase = "working"
            #same as the machine logic
            if self.break_rate <= 0.0:
                s.will_break = False
                s.sigma = self.proc_time
            else:
                time_to_break = s.rng.expovariate(self.break_rate)
                if time_to_break < self.proc_time:
                    s.will_break = True
                    s.sigma = time_to_break
                else:
                    s.will_break = False
                    s.sigma = self.proc_time
        
            

        if self.in_repair in inputs:
            s.phase = "repairing"
            s.sigma = self.repair_time
            

        if s.phase == "idle":
            # if the preference is A, other is B, otherwise A only
            other = "B" if s.preference == "A" else "A"
            level={"A": s.level_a, "B": s.level_b}

            # if it is A, the preference, then requested is kind A 
            if level[s.preference] > 0:
                s.requested = s.preference
            # if it is B 
            elif level[other] > 0:
                s.requested = other
            else:
                s.requested = None


            if s.requested is not None:
                s.phase = "request"
                s.sigma = 0.0

        return self.state
        
        #raise NotImplementedError("TODO: Oven.extTransition")

    def timeAdvance(self):
        return self.state.sigma
        #raise NotImplementedError("TODO: Oven.timeAdvance")

    def outputFnc(self):
        s=self.state

        #basically says what it is about to do but doesn't do it 
        #Its the internal transition that does the actual work
        if s.phase == "request":
            if s.requested == "A":
                return {self.out_request_a: ["request"]}
            elif s.requested == "B":
                return {self.out_request_b: ["request"]}
        elif s.phase == "working":
            if s.will_break:
                return {self.out_repair_request: [self.machine_id]}
            if s.held.kind == "A":
                return {self.out_part_a: [s.held]}
            elif s.held.kind == "B":
                return {self.out_part_b: [s.held]}
        elif s.phase == "repairing":
            return {self.out_repair_release: [self.machine_id]}
        return {}

        #raise NotImplementedError("TODO: Oven.outputFnc")

    def intTransition(self):
        s=self.state
        s.current_time += s.sigma

        #the actual changes 
        # if working then update the time first for statistics and it break, wait for 
        # repair, set phase to waiting for repair, and sigma to INF, and breakdown +1
        # if doesn't break, then completed +1 , no part is held then, phase becomes idle
        # sigma again INF

        if s.phase == "working":
            s.time_working += s.sigma
            if s.will_break:
                s.phase="waiting_for_repair"
                s.sigma=INF
                s.num_breakdowns += 1
                
            else:
                s.num_completed += 1
                s.held = None
                s.phase="idle"
                s.sigma=INF

                # once again, the preference logic, but we implement it here
                other = "B" if s.preference == "A" else "A"
                level={"A": s.level_a, "B": s.level_b}
                if level[s.preference] > 0:
                    s.requested = s.preference
                elif level[other] > 0:
                    s.requested = other
                else:
                    s.requested = None
                if s.requested is not None:
                    s.phase = "request"
                    s.sigma = 0.0

        elif s.phase == "repairing":
            s.time_repairing += s.sigma
            s.phase="working"
            if self.break_rate <= 0.0:
                s.will_break = False
                s.sigma = self.proc_time
            else:
                time_to_break = s.rng.expovariate(self.break_rate)
                if time_to_break < self.proc_time:
                    s.will_break = True
                    s.sigma = time_to_break
                else:
                    s.will_break = False
                    s.sigma = self.proc_time

        elif s.phase == "request":
            s.phase="waiting_part"
            s.sigma=INF
        return self.state
        # raise NotImplementedError("TODO: Oven.intTransition")

    def confTransition(self, inputs):
        return default_conf(self, inputs)

    def get_statistics(self, simulation_time):
        return station_statistics(self.state, simulation_time)


class CombinerState:
    def __init__(self, seed):
        self.phase = "idle"
        self.sigma = INF
        self.current_time = 0.0
        self.held_a = None
        self.held_b = None
        self.level_a = 0
        self.level_b = 0
        self.rng = random.Random(seed)
        self.time_working = 0.0
        self.time_waiting = 0.0
        self.time_repairing = 0.0
        self.num_breakdowns = 0
        self.num_completed = 0
        self.will_break=False

    def __repr__(self):
        return f"CombinerState(phase={self.phase}, held=({self.held_a}, {self.held_b}))"


class Combiner(AtomicDEVS):
    """
    Assembles one C from one processed A and one processed B.

    Request from both upstream queues in the same output, or from neither.
    Do not request while one of those queues is empty, and do not keep one
    part while waiting for the other queue to become non-empty.
    The finished C leaves on out_part. Breakdowns and repairs follow Machine.
    """

    def __init__(self, proc_time, repair_time, break_rate, seed):
        super().__init__("Combiner")
        self.machine_id = "combiner"
        self.proc_time = proc_time
        self.repair_time = repair_time
        self.break_rate = break_rate
        self.in_level_a = self.addInPort("in_level_a")
        self.in_level_b = self.addInPort("in_level_b")
        self.in_part_a = self.addInPort("in_part_a")
        self.in_part_b = self.addInPort("in_part_b")
        self.in_repair = self.addInPort("in_repair")
        self.out_request_a = self.addOutPort("out_request_a")
        self.out_request_b = self.addOutPort("out_request_b")
        self.out_part = self.addOutPort("out_part")
        self.out_repair_request = self.addOutPort("out_repair_request")
        self.out_repair_release = self.addOutPort("out_repair_release")
        self.state = CombinerState(seed)


    def extTransition(self, inputs):
        s=self.state
        s.current_time += self.elapsed
        if s.phase == "working":
            s.time_working +=self.elapsed
        elif s.phase == "waiting_for_repair":
            s.time_waiting += self.elapsed
        elif s.phase == "repairing":
            s.time_repairing += self.elapsed


        if s.sigma < INF:
            s.sigma = max(0.0, s.sigma - self.elapsed)

        if self.in_level_a in inputs:
            s.level_a = unwrap(inputs[self.in_level_a])
        if self.in_level_b in inputs:
            s.level_b = unwrap(inputs[self.in_level_b])

        Part=None
        if self.in_part_a in inputs:
            Part = unwrap(inputs[self.in_part_a])
            s.held_a = Part

        if self.in_part_b in inputs:
            Part = unwrap(inputs[self.in_part_b])
            s.held_b = Part

        if Part is not None and s.held_a is not None and s.held_b is not None:
            s.phase = "working"

            if self.break_rate <= 0.0:
                s.will_break = False
                s.sigma = self.proc_time
            else:
                time_to_break = s.rng.expovariate(self.break_rate)
                if time_to_break < self.proc_time:
                    s.will_break = True
                    s.sigma = time_to_break
                else:
                    s.will_break = False
                    s.sigma = self.proc_time
        
            

        if self.in_repair in inputs:
            s.phase = "repairing"
            s.sigma = self.repair_time
            

        if s.phase == "idle" and s.level_a > 0 and s.level_b > 0:
            s.phase = "request"
            s.sigma = 0.0

        return self.state
    #raise NotImplementedError("TODO: Combiner.extTransition")

    def timeAdvance(self):
        return self.state.sigma
        #raise NotImplementedError("TODO: Combiner.timeAdvance")

    def outputFnc(self):
        s=self.state
        if s.phase == "request":
            return {self.out_request_a: ["request"], self.out_request_b: ["request"]}
        elif s.phase == "working":
            if s.will_break:
                return {self.out_repair_request: [self.machine_id]}
            return {self.out_part: [ProductC(s.held_a, s.held_b)]}
        elif s.phase == "repairing":
            return {self.out_repair_release: [self.machine_id]}

        return {}
        #raise NotImplementedError("TODO: Combiner.outputFnc")

    def intTransition(self):
        s=self.state
        s.current_time += s.sigma
        if s.phase == "working":
            s.time_working +=s.sigma
            if s.will_break:
                s.phase="waiting_for_repair"
                s.sigma=INF
                s.num_breakdowns += 1
            else:
                s.num_completed += 1
                s.held_a = None
                s.held_b = None
                s.phase="idle"
                s.sigma=INF

                # the logic is almost the same as the Oven, but here we need both the parts 
                # of kind A and B, so we use
                if s.level_a > 0 and s.level_b > 0:
                    s.phase = "request"
                    s.sigma = 0.0
        elif s.phase == "repairing":
            s.time_repairing += s.sigma
            s.phase="working"
            if self.break_rate <= 0.0:
                s.will_break = False
                s.sigma = self.proc_time
            else:
                time_to_break = s.rng.expovariate(self.break_rate)
                if time_to_break < self.proc_time:
                    s.will_break = True
                    s.sigma = time_to_break
                else:
                    s.will_break = False
                    s.sigma = self.proc_time
        elif s.phase == "request":
            s.phase="waiting_part"
            s.sigma=INF
        return self.state
        #raise NotImplementedError("TODO: Combiner.intTransition")

    def confTransition(self, inputs):
        return default_conf(self, inputs)

    def get_statistics(self, simulation_time):
        return station_statistics(self.state, simulation_time)


class PoolState:
    def __init__(self, available):
        self.available = available
        self.waiting = []
        self.phase = "idle"
        self.sigma = INF
        self.current_time = 0.0
        self.resting = []

    def __repr__(self):
        return f"PoolState(free={self.available}, waiting={self.waiting}, phase={self.phase})"


class RepairPool(AtomicDEVS):
    """
    Shared repair crew.

    Under FIFO, requests are served in arrival order. Requests that arrive at
    the same simulation time are ordered by FIFO_TIE.
    Under priority, every waiting request is ordered by PRIORITY.
    A repairman who has just been released waits rest_delay before the next
    assignment. Send the assignment on out_repair_{machine_id}; do not send it
    from inside extTransition.
    """

    def __init__(self, num_repairmen=4, rest_delay=1.0, policy=RepairPolicy.FIFO):
        super().__init__("RepairPool")
        if num_repairmen < 0:
            raise ValueError("num_repairmen cannot be negative")
        if rest_delay < 0:
            raise ValueError("rest_delay cannot be negative")
        self.rest_delay = rest_delay
        self.policy = normalize_policy(policy)
        self.in_request = {}
        self.in_finished = {}
        self.out_repair = {}
        for machine in FIFO_TIE:
            self.in_request[machine] = self.addInPort(f"in_request_{machine}")
            self.in_finished[machine] = self.addInPort(f"in_finished_{machine}")
            self.out_repair[machine] = self.addOutPort(f"out_repair_{machine}")
        self.state = PoolState(num_repairmen)


    def _next_machine(self):
        # Select request using FIFO
        if self.policy == RepairPolicy.FIFO:
            return min(
                self.state.waiting,
                key=lambda request: (request[0], FIFO_TIE.index(request[1]))
            )

        # Select request using priority
        return min(
            self.state.waiting,
            key=lambda request: (PRIORITY.index(request[1]), request[0])
        )

    def _finish_resting(self):
        remaining = []

        # Rested repairmen available again
        for ready_time in self.state.resting:
            if ready_time <= self.state.current_time:
                self.state.available += 1
            else:
                remaining.append(ready_time)

        self.state.resting = remaining

    def _schedule(self):
        # Assign repairman if possible
        if self.state.available > 0 and self.state.waiting:
            self.state.phase = "assign"
            self.state.sigma = 0.0

        # Wait for next rest completion
        elif self.state.resting:
            self.state.phase = "rest"
            self.state.sigma = max(0.0, min(self.state.resting) - self.state.current_time)

        # Wait for next input
        else:
            self.state.phase = "idle"
            self.state.sigma = INF

    def extTransition(self, inputs):
        self.state.current_time += self.elapsed

        self._finish_resting()

        for machine_id in FIFO_TIE:

            # Receive repair request
            if self.in_request[machine_id] in inputs:
                self.state.waiting.append((self.state.current_time, machine_id))

            # Receive returned repairman
            if self.in_finished[machine_id] in inputs:
                ready_time = self.state.current_time + self.rest_delay
                self.state.resting.append(ready_time)

        self._finish_resting()
        self._schedule()

        return self.state

    def timeAdvance(self):
        return self.state.sigma

    def outputFnc(self):
        # Send repairman to selected station
        if self.state.phase == "assign":
            request = self._next_machine()
            machine_id = request[1]

            return {self.out_repair[machine_id]: ["repairman"]}

        return {}

    def intTransition(self):
        self.state.current_time += self.state.sigma

        # Remove assigned request
        if self.state.phase == "assign":
            request = self._next_machine()
            self.state.waiting.remove(request)
            self.state.available -= 1

        self._finish_resting()
        self._schedule()

        return self.state


    def confTransition(self, inputs):
        return default_conf(self, inputs)

