"""Editör tanılarını mevcut FDX derleyicisinden, kaynak metin konumuyla üretir."""
from ..dax import DaxSyntaxError, parse
from ..model.semantic import ModelError
from . import CompileError, MeasureCompiler, QueryRequest, SqlGenerator


def validate_expression(model, expression, row_table=None):
    try:
        parse(expression)
        if row_table is not None:
            MeasureCompiler(model).row_predicate(expression, row_table)
        else:
            SqlGenerator(model).compile(QueryRequest([], [], expressions=[("değer", expression)]))
    except (DaxSyntaxError, CompileError, ModelError) as exc:
        span = getattr(exc, "span", None)
        # Başka bir ölçüden taşınan konumu açık ifadenin üzerine işaretleme.
        if getattr(exc, "source", expression) not in (None, expression):
            span = None
        return {"ok": False, "errors": [{"message": getattr(exc, "message", str(exc)),
                "start": span.start if span else None, "end": span.end if span else None}]}
    return {"ok": True, "errors": []}
