"""Gate a legacy API at its actual transport without replacing its report logic."""
from copy import copy
import sys

REFUSALS = {
    'budget': '今日模型请求已达统一限额；原文保留，未发送请求。',
    'concurrency': '其他任务正在使用模型，当前未重复发送请求。',
    'duplicate': '本报告已有模型请求记录，未重复调用。',
}


class BudgetedLegacyGenerator:
    def __init__(self, original, budget):
        if not callable(getattr(original, '_transport', None)):
            raise ValueError('unsupported_legacy_generator')
        self.original, self.call_budget = original, budget
        self.failure = sys.modules[type(original).__module__].activity_state

    def __getattr__(self, name):
        return getattr(self.original, name)

    def generate(self, report):
        refused = []
        # The legacy generator is stateless except for its transport and server
        # credentials. A shallow copy keeps the original instance untouched.
        generator = copy(self.original)
        if hasattr(generator, 'call_budget'):
            generator.call_budget = None

        def transport(request):
            try:
                with self.call_budget.request(report.id):
                    return self.original._transport(request)
            except self.call_budget.refusal_error as error:
                refused.append(error.code)
                raise

        generator._transport = transport
        result = generator.generate(report)
        # Older generators normalize transport errors to network failure. Restore
        # the precise local refusal after their normal validation has returned.
        return self.failure('failed', REFUSALS[refused[0]]) if refused else result


def attach_legacy_budget(application, budget):
    coordinator = application.state.report_coordinator
    imports = application.state.import_service
    if getattr(coordinator, '_shared_budget_attached', False):
        raise ValueError('legacy_budget_already_attached')
    if getattr(imports.activity_generator, 'call_budget', None) is not None:
        raise ValueError('legacy_budget_already_configured')
    imports.activity_generator = BudgetedLegacyGenerator(imports.activity_generator, budget)
    drain, state = coordinator.drain_once, coordinator.state

    def drain_once():
        try:
            with budget.work_slot():
                return False if not budget.available() else drain()
        except budget.refusal_error:
            return False

    def budget_state():
        result = state()
        if not budget.available():
            result.update(paused=True, reason='今日模型请求已达统一限额，未处理报告保留排队，下一个北京时间日继续。')
        return result

    coordinator.drain_once, coordinator.state = drain_once, budget_state
    coordinator._shared_budget_attached = True
    application.state.model_budget = budget
