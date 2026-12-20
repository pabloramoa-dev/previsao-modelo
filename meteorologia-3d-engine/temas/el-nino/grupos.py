GRUPOS = {
    "sul": ["pr", "sc", "rs"],
    "norte_nordeste": ["ac", "am", "ap", "pa", "ro", "rr", "to", "al", "ba", "ce", "ma", "pb", "pe", "pi", "rn", "se"],
    "centro_sudeste": ["sp", "rj", "mg", "es", "go", "mt", "ms", "df"],
}


def grupo_de(uf):
    return next(g for g, ufs in GRUPOS.items() if uf in ufs)
