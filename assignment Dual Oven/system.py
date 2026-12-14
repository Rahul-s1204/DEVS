"""Coupled production line for the shared oven.

Create the blocks here. The couplings, and which block fires when several
are scheduled at the same instant, are left to you. The extension tasks
(a second oven, spoilage, finite queues) are not part of this starter:
add the blocks and ports those need yourself.
"""

import random

from pypdevs.DEVS import CoupledDEVS

from atomicdevs import (
    Combiner,
    Generator,
    Machine,
    Oven,
    Queue,
    RepairPolicy,
    RepairPool,
    Sink,
    normalize_policy,
)


class ProductionLine(CoupledDEVS):
    def __init__(
        self,
        seed=0,
        target_num=500,
        arrival_rate=1.0 / 600.0,
        oven_time=180.0,
        process_time=300.0,
        combine_time=240.0,
        repair_time=600.0,
        rest_delay=1.0,
        break_rate=0.0,
        num_repairmen=4,
        repair_policy=RepairPolicy.FIFO,
        
    ):
        super().__init__("ProductionLine")
        repair_policy = normalize_policy(repair_policy)

        # One random stream per block, drawn in this fixed order.
        master = random.Random(seed)
        sub = lambda: master.randrange(1 << 31)

        generator_a = self.addSubModel(Generator("GeneratorA", "A", sub(), arrival_rate))
        generator_b = self.addSubModel(Generator("GeneratorB", "B", sub(), arrival_rate))
        queue_1 = self.addSubModel(Queue("Queue1"))
        queue_2 = self.addSubModel(Queue("Queue2"))
        queue_3 = self.addSubModel(Queue("Queue3"))
        queue_4 = self.addSubModel(Queue("Queue4"))
        queue_5 = self.addSubModel(Queue("Queue5"))
        queue_6 = self.addSubModel(Queue("Queue6"))
        queue_7 = self.addSubModel(Queue("Queue7"))

        
        oven_a= self.addSubModel(Machine("OvenA", "ovenA", oven_time, repair_time, break_rate, sub()))
        oven_b= self.addSubModel(Machine("OvenB", "ovenB", oven_time, repair_time, break_rate, sub()))
        
        #oven = self.addSubModel(Oven(oven_time, repair_time, break_rate, sub()))
        process_a = self.addSubModel(
            Machine("ProcessA", "processA", process_time, repair_time, break_rate, sub())
        )
        process_b = self.addSubModel(
            Machine("ProcessB", "processB", process_time, repair_time, break_rate, sub())
        )
        combiner = self.addSubModel(Combiner(combine_time, repair_time, break_rate, sub()))
        pool = self.addSubModel(RepairPool(num_repairmen, rest_delay, repair_policy))
        sink = self.addSubModel(Sink(target_num))

        # TODO: couple the shared-oven line.
        # Generator A feeds queue 1 and generator B feeds queue 2.
        # The oven pulls from queues 1 and 2. Heated A goes to queue 3 and heated B to queue 4.
        # Process A pulls from queue 3 into queue 5. Process B pulls from queue 4 into queue 6.
        # The combiner pulls from queues 5 and 6 and pushes C into queue 7. The sink pulls from queue 7.
        # Each station asks the repair pool for a repairman and sends that repairman back;
        # the pool's assignment returns to the station's in_repair port.


        # Generators to input queues
        self.connectPorts(generator_a.out_part, queue_1.in_part)
        self.connectPorts(generator_b.out_part, queue_2.in_part)

        # Queue 1 to Oven a
        self.connectPorts(queue_1.out_level, oven_a.in_level)
        self.connectPorts(queue_1.out_part, oven_a.in_part)
        self.connectPorts(oven_a.out_request, queue_1.in_request)

        # Queue 2 to Oven b
        self.connectPorts(queue_2.out_level, oven_b.in_level)
        self.connectPorts(queue_2.out_part, oven_b.in_part)
        self.connectPorts(oven_b.out_request, queue_2.in_request)

        # Oven to queues 3 and 4
        self.connectPorts(oven_a.out_part, queue_3.in_part)
        self.connectPorts(oven_b.out_part, queue_4.in_part)

        # Queue 3 to Process A
        self.connectPorts(queue_3.out_level, process_a.in_level)
        self.connectPorts(queue_3.out_part, process_a.in_part)
        self.connectPorts(process_a.out_request, queue_3.in_request)

        # Queue 4 to Process B
        self.connectPorts(queue_4.out_level, process_b.in_level)
        self.connectPorts(queue_4.out_part, process_b.in_part)
        self.connectPorts(process_b.out_request, queue_4.in_request)

        # Processing machines to queues 5 and 6
        self.connectPorts(process_a.out_part, queue_5.in_part)
        self.connectPorts(process_b.out_part, queue_6.in_part)

        # Queue 5 to Combiner
        self.connectPorts(queue_5.out_level, combiner.in_level_a)
        self.connectPorts(queue_5.out_part, combiner.in_part_a)
        self.connectPorts(combiner.out_request_a, queue_5.in_request)

        # Queue 6 to Combiner
        self.connectPorts(queue_6.out_level, combiner.in_level_b)
        self.connectPorts(queue_6.out_part, combiner.in_part_b)
        self.connectPorts(combiner.out_request_b, queue_6.in_request)

        # Combiner to Queue 7
        self.connectPorts(combiner.out_part, queue_7.in_part)

        # Queue 7 to Sink
        self.connectPorts(queue_7.out_level, sink.in_level)
        self.connectPorts(queue_7.out_part, sink.in_part)
        self.connectPorts(sink.out_request, queue_7.in_request)

        # Connect each station to repair pool
        for station in (oven_a, oven_b,  process_a, process_b, combiner):
            machine_id = station.machine_id
            self.connectPorts(station.out_repair_request, pool.in_request[machine_id])
            self.connectPorts(pool.out_repair[machine_id], station.in_repair)
            self.connectPorts(station.out_repair_release, pool.in_finished[machine_id])


        self.generator_a = generator_a
        self.generator_b = generator_b
        self.queues = {
            "1": queue_1,
            "2": queue_2,
            "3": queue_3,
            "4": queue_4,
            "5": queue_5,
            "6": queue_6,
            "7": queue_7,
        }
        self.oven_A = oven_a
        self.oven_B = oven_b
        self.process_a = process_a
        self.process_b = process_b
        self.combiner = combiner
        self.pool = pool
        self.sink = sink
        self.repair_policy = repair_policy
        self.stations = {
            "ovenA": oven_a,
            "ovenB" : oven_b,
            "processA": process_a,
            "processB": process_b,
            "combiner": combiner,
        }

    def select(self, imm_children):
        """
        Classic DEVS calls this when more than one component is imminent.
        Return the one that fires now.

        TODO: the repair pool assigns a repairman from the requests it has
        already received. A request or a release that is imminent at this same
        instant has to reach the pool first. Do not rely on the component names
        to produce that order.
        """
        for model_type in (Generator, Queue, (Machine, Combiner), Sink, RepairPool):
            for model in imm_children:
                if isinstance(model, model_type):
                    return model

        return imm_children[0]
