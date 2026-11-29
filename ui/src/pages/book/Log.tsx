import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { usePoll } from "@/lib/api"

export function LogTab({ base }: { base: string }) {
  const { data } = usePoll<{ lines: string[] }>(base + "/log?lines=200", 4000)
  return (
    <Card>
      <CardHeader><CardTitle>Job log</CardTitle><CardDescription>Latest 200 lines. The full log is in <code>work/&lt;book&gt;/logs/job.log</code>.</CardDescription></CardHeader>
      <CardContent>
        <pre className="bg-[#0f1b26] text-[#d6dee6] rounded-lg p-4 text-xs leading-relaxed max-h-[60vh] overflow-auto whitespace-pre-wrap">
          {(data?.lines || []).map((l, i) => (
            <div key={i} className={l.includes(" WARNING ") ? "text-amber-300" : l.includes(" ERROR ") ? "text-red-300" : ""}>{l}</div>
          ))}
        </pre>
      </CardContent>
    </Card>
  )
}
