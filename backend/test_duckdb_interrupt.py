import duckdb
import threading
import time

con = duckdb.connect()

def interrupt_query():
    print("Interrupt requested...")
    con.interrupt()

timer = threading.Timer(0.2, interrupt_query)
timer.start()

start = time.perf_counter()

try:
    con.execute(
        "SELECT SUM(i) FROM range(100000000000) AS t(i)"
    ).fetchone()

    print("QUERY COMPLETED")

except duckdb.InterruptException:
    print("QUERY INTERRUPTED")

finally:
    timer.cancel()
    timer.join()
    con.close()

elapsed = time.perf_counter() - start

print(f"Elapsed: {elapsed:.3f} seconds")