# worker.py
import sys
from services.worker_orchestrator import WorkerOrchestrator

if __name__ == '__main__':
    if len(sys.argv) > 1:
        user_id = int(sys.argv[1])
        orchestrator = WorkerOrchestrator(user_id)
        orchestrator.run()
    else:
        print("Usage: python worker.py <user_id>")
