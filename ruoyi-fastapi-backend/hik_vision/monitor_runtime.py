"""One background job per camera, independent of browser preview connections."""
import asyncio


class MonitorRuntime:
    def __init__(self):
        self.stopped = False
        self.generation = 0
        self.tasks = {}
        self.frames = {}
        self.viewers = {}
        self.errors = {}
        self.warnings = []
        self.lock = asyncio.Lock()

    def ensure(self, camera_id, runner):
        if self.stopped:
            return False
        task = self.tasks.get(camera_id)
        if task is None or task.done():
            self.errors.pop(camera_id, None)
            self.tasks[camera_id] = asyncio.create_task(self._run(camera_id, runner))
        return True

    async def _run(self, camera_id, runner):
        try:
            await runner()
        except asyncio.CancelledError:
            raise
        except Exception:
            self.errors[camera_id] = '后台监测任务中断，请重新开始监测'

    def publish(self, camera_id, packet):
        if not self.stopped:
            previous = self.frames.get(camera_id, (0, None))[0]
            self.frames[camera_id] = (previous + 1, packet)

    async def stop(self):
        self.stopped = True
        self.generation += 1
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.tasks.clear()
        self.frames.clear()
        self.errors.clear()

    def snapshot(self):
        return {'stopped': self.stopped, 'generation': self.generation,
                'running_cameras': [key for key, task in self.tasks.items() if not task.done()],
                'errors': dict(self.errors)}


monitor_runtime = MonitorRuntime()
