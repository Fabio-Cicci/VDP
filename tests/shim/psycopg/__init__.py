"""SOLO TEST: sottoinsieme di psycopg 3 sopra libpq (ctypes), per ambienti senza il pacchetto."""
import ctypes as C
import json

pq = C.CDLL("libpq.so.5")
for name, res, args in [
    ("PQconnectdb", C.c_void_p, [C.c_char_p]), ("PQstatus", C.c_int, [C.c_void_p]),
    ("PQerrorMessage", C.c_char_p, [C.c_void_p]), ("PQfinish", None, [C.c_void_p]),
    ("PQexecParams", C.c_void_p, [C.c_void_p, C.c_char_p, C.c_int, C.c_void_p, C.POINTER(C.c_char_p), C.c_void_p, C.c_void_p, C.c_int]),
    ("PQresultStatus", C.c_int, [C.c_void_p]), ("PQresultErrorMessage", C.c_char_p, [C.c_void_p]),
    ("PQntuples", C.c_int, [C.c_void_p]), ("PQnfields", C.c_int, [C.c_void_p]),
    ("PQfname", C.c_char_p, [C.c_void_p, C.c_int]), ("PQftype", C.c_uint, [C.c_void_p, C.c_int]),
    ("PQgetvalue", C.c_char_p, [C.c_void_p, C.c_int, C.c_int]), ("PQgetisnull", C.c_int, [C.c_void_p, C.c_int, C.c_int]),
    ("PQclear", None, [C.c_void_p]),
]:
    f = getattr(pq, name)
    f.restype, f.argtypes = res, args

CAST = {20: int, 21: int, 23: int, 1700: float, 3802: json.loads}


class Error(Exception):
    pass


class Cursor:
    def __init__(self, rows, description):
        self.rows, self.description = rows, description

    def fetchall(self):
        return self.rows


class Connection:
    def __init__(self, dsn):
        self.c = pq.PQconnectdb(dsn.encode())
        if pq.PQstatus(self.c):
            raise Error(pq.PQerrorMessage(self.c).decode())
        self.execute("BEGIN")

    def execute(self, sql, params=()):
        parts = sql.split("%s")
        sql = parts[0] + "".join(f"${i}{p}" for i, p in enumerate(parts[1:], 1))
        values = (C.c_char_p * len(params))(*[None if p is None else str(p).encode() for p in params])
        r = pq.PQexecParams(self.c, sql.encode(), len(params), None, values, None, None, 0)
        try:
            status = pq.PQresultStatus(r)
            if status not in (1, 2):
                raise Error(pq.PQresultErrorMessage(r).decode())
            if status == 1:
                return Cursor([], None)
            cols = [(pq.PQfname(r, j).decode(), pq.PQftype(r, j)) for j in range(pq.PQnfields(r))]
            rows = [{n: None if pq.PQgetisnull(r, i, j) else CAST.get(t, str)(pq.PQgetvalue(r, i, j).decode())
                     for j, (n, t) in enumerate(cols)} for i in range(pq.PQntuples(r))]
            return Cursor(rows, cols)
        finally:
            pq.PQclear(r)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        try:
            self.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            pq.PQfinish(self.c)


def connect(dsn, row_factory=None):
    return Connection(dsn)
