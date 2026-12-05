
import time


DIRECTIONS = ["NORTH", "EAST", "SOUTH", "WEST"]


class TrafficDecision:
    def __init__(
        self,
        min_green=5,
        base_green=5,
        seconds_per_vehicle=2,
        max_green=20,
        yellow_seconds=3,
        all_red_seconds=1,
    ):
        self.min_green = min_green
        self.base_green = base_green
        self.seconds_per_vehicle = seconds_per_vehicle
        self.max_green = max_green
        self.yellow_seconds = yellow_seconds
        self.all_red_seconds = all_red_seconds

        self.current_direction = "NORTH"
        self.phase = "GREEN"
        self.phase_started = time.monotonic()
        self.green_duration = min_green
        self.last_served = "WEST"

    def _get_counts(self, lane_counts):
        counts = {}

        for direction in DIRECTIONS:
            counts[direction] = sum(
                count
                for name, count in lane_counts.items()
                if direction in name.upper()
            )

        return counts

    def _choose_next_direction(self, counts):
        # Select the highest-demand approach.
        # On ties, use a rotating order to avoid favoring one direction.
        start = (
            DIRECTIONS.index(self.last_served) + 1
        ) % len(DIRECTIONS)

        order = [
            DIRECTIONS[(start + i) % len(DIRECTIONS)]
            for i in range(len(DIRECTIONS))
        ]

        return max(order, key=lambda direction: counts[direction])

    def _start_green(self, direction, counts, now):
        self.current_direction = direction
        self.last_served = direction
        self.phase = "GREEN"
        self.phase_started = now

        requested = (
            self.base_green
            + counts[direction] * self.seconds_per_vehicle
        )

        self.green_duration = max(
            self.min_green,
            min(self.max_green, requested)
        )

    def update(self, lane_counts):
        now = time.monotonic()
        counts = self._get_counts(lane_counts)
        elapsed = now - self.phase_started

        if self.phase == "GREEN" and elapsed >= self.green_duration:
            self.phase = "YELLOW"
            self.phase_started = now

        elif self.phase == "YELLOW" and elapsed >= self.yellow_seconds:
            self.phase = "ALL_RED"
            self.phase_started = now

        elif self.phase == "ALL_RED" and elapsed >= self.all_red_seconds:
            next_direction = self._choose_next_direction(counts)
            self._start_green(next_direction, counts, now)

        # Exactly one direction can be green or yellow.
        signals = {
            direction: "RED"
            for direction in DIRECTIONS
        }

        if self.phase in ("GREEN", "YELLOW"):
            signals[self.current_direction] = self.phase

        return {
            "phase": self.phase,
            "direction": self.current_direction,
            "green_duration": self.green_duration,
            "signals": signals,
            "counts": counts,
        }
