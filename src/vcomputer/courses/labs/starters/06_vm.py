def run(program, memory):
    # TODO: прочитайте program[pc] и увеличьте pc перед выполнением команды, даже HALT.
    # Работайте с копией памяти. Ограничьте выполнение сотней шагов.
    return {"acc": 0, "memory": list(memory), "pc": 0, "halted": False}


if __name__ == "__main__":
    print("Состояние после остановки", run([["LOAD", 0], ["HALT"]], [7]))
