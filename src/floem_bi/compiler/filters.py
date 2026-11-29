"""Alan seçimi ve karşılaştırma filtrelerinin ortak IR gösterimi."""

from . import ir
from .measures import CompileError


def field_filter(column, operator, values):
    field = ir.Col(column)
    if operator in ("in", "not_in"):
        if not values:
            raise CompileError(f"{column}: '{operator}' filtresi en az bir değer ister")
        members = tuple(ir.Lit(value) for value in values if value is not None)
        blank = ir.IsBlank(field)
        if not members:
            match = blank
        elif None in values:
            match = ir.Bin("OR", blank, ir.InList(field, members))
        else:
            match = ir.Bin("AND", ir.Not(blank), ir.InList(field, members))
        return ir.Not(match) if operator == "not_in" else match
    if operator == "between":
        if len(values) != 2:
            raise CompileError(f"{column}: 'between' filtresi iki değer ister")
        return ir.Bin("AND", ir.Bin(">=", field, ir.Lit(values[0])), ir.Bin("<=", field, ir.Lit(values[1])))
    if len(values) != 1:
        raise CompileError(f"{column}: '{operator}' filtresi tek değer ister")
    if values[0] is None and operator in ("eq", "ne"):
        blank = ir.IsBlank(field)
        return blank if operator == "eq" else ir.Not(blank)
    symbol = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[operator]
    return ir.Bin(symbol, field, ir.Lit(values[0]))
