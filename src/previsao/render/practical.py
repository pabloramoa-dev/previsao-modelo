"""A previsão rotineira não inclui conselhos no rodapé."""
import math

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def tips(locations):
    """Sem conselhos rotineiros; os avisos oficiais mantêm as orientações próprias."""
    return []
