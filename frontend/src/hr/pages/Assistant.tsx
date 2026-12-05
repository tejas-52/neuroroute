// Full-page HR Assistant: a short conversation about your own records and the company's policies.
import PolicyAssistant from "../PolicyAssistant";
import { PageHeader, useMe } from "../kit";
import { useRoute } from "../router";

export default function Assistant() {
  const { me } = useMe();
  const route = useRoute();
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="HR Assistant" sample={me.organization.is_sample}
        sub="Ask in your own words. It reads only your own records and the policies your role can open, and it never changes anything." />
      <PolicyAssistant full initial={route.query.get("q") ?? undefined} />
      <div className="mt-6 grid gap-3 border-t border-line2 pt-4 text-xs text-ink2 sm:grid-cols-3">
        <p><strong className="font-medium text-ink">Your records:</strong> leave balances, released payslips, appraisal dates, goals, attendance, courses.</p>
        <p><strong className="font-medium text-ink">Policies:</strong> answers quote the policy section they come from.</p>
        <p><strong className="font-medium text-ink">Not here:</strong> anyone else's data, and anything not yet released (for example this month's payroll).</p>
      </div>
    </div>
  );
}
