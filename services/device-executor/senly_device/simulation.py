from collections.abc import Callable


class SimulatedInputAdapter:
    environment_mode = "SIMULATED"

    def __init__(self) -> None:
        self.input_count = 0

    def apply(self) -> str:
        self.input_count += 1
        return f"simulated:local-input:{self.input_count}"

    def execute(self, before_input: Callable[[Callable[[], str]], str]) -> str:
        return before_input(self.apply)
