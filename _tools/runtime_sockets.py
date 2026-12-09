"""Own only this launch's listeners and clients, with bounded socket shutdown."""
import os
import socket
import threading
import time


class LaunchOwner:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.stopped = False

    def start(self, factory):
        with self.lock:
            if self.stopped or self.process is not None:
                raise RuntimeError('Game launch cancelled or already started')
            self.process = factory()
            return self.process

    def stop(self):
        with self.lock:
            self.stopped = True
            return self.process


class RuntimeSockets:
    def __init__(self, ports, log=print):
        self.log = log
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.listeners = {}
        self.clients = set()
        self.threads = set()
        try:
            for port in ports:
                listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                try:
                    if os.name == 'nt':
                        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    listener.bind(('127.0.0.1', port))
                    listener.listen(32)
                    listener.settimeout(.25)
                    self.listeners[port] = listener
                except BaseException:
                    listener.close()
                    raise
        except BaseException:
            self.close()
            raise

    def serve(self, port, handler, bridge=None):
        listener = self.listeners[port]
        self.log('LISTEN %d' % port)
        while not self.stopped.is_set():
            try:
                client, address = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                if self.stopped.is_set():
                    break
                raise
            with self.lock:
                if self.stopped.is_set():
                    client.close()
                    break
                self.clients.add(client)
                worker = threading.Thread(target=self._handle,
                    args=(client, address, handler, bridge), daemon=True)
                self.threads.add(worker)
                worker.start()

    def _handle(self, client, address, handler, bridge):
        try:
            if bridge is None:
                handler(client, address)
            else:
                handler(client, address, bridge)
        except Exception as exc:
            if not self.stopped.is_set():
                self.log('CONNECTION_HANDLER_FAILED: %r' % exc)
        finally:
            client.close()
            with self.lock:
                self.clients.discard(client)
                self.threads.discard(threading.current_thread())

    def close(self, timeout=3):
        self.stopped.set()
        with self.lock:
            sockets = list(self.listeners.values()) + list(self.clients)
            workers = list(self.threads)
        for connection in sockets:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                connection.close()
            except OSError:
                pass
        deadline = time.monotonic() + timeout
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join(max(0, deadline - time.monotonic()))


def cleanup_owned(process, sockets, sessions, flush):
    """Finish all independent cleanup steps even if one resource is already gone."""
    failures = []
    if process is not None:
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except Exception:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)
        except Exception as exc:
            failures.append('owned game shutdown: %r' % exc)
    try:
        sockets.close()
    except Exception as exc:
        failures.append('owned socket shutdown: %r' % exc)
    try:
        flush()
    except Exception as exc:
        failures.append('save flush: %r' % exc)
    for session in reversed(sessions):
        if hasattr(session, 'detach'):
            if getattr(session, 'is_detached', False) is True:
                continue
            try:
                session.detach()
            except Exception as exc:
                failures.append('session detach: %r' % exc)
    return failures
