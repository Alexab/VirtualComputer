def encode_runs(values):
    # TODO: записывай пары [длина серии, значение].
    return []


def decode_runs(encoded):
    # TODO: разверни пары обратно в список значений.
    return []


def round_trip(values):
    encoded = encode_runs(values)
    return [encoded, decode_runs(encoded)]
