"""Divide texto en fragmentos con solapamiento, respetando párrafos cuando se puede."""


def fragmentar(texto: str, max_chars: int = 1500, solape: int = 200) -> list[str]:
    texto = texto.strip()
    if not texto:
        return []
    if len(texto) <= max_chars:
        return [texto]

    parrafos = [p.strip() for p in texto.split("\n\n") if p.strip()]
    fragmentos, actual = [], ""
    for p in parrafos:
        while len(p) > max_chars:                      # párrafo gigante: cortar
            if actual:
                fragmentos.append(actual)
                actual = ""
            fragmentos.append(p[:max_chars])
            p = p[max_chars - solape:]
        if len(actual) + len(p) + 2 <= max_chars:
            actual = f"{actual}\n\n{p}" if actual else p
        else:
            fragmentos.append(actual)
            cola = actual[-solape:] if solape else ""
            actual = f"{cola}\n\n{p}" if cola else p
    if actual:
        fragmentos.append(actual)
    return fragmentos
