import { useEffect, useState } from "react"
import { Toaster } from "sonner"
import { BookOpen, CircleDollarSign, Library, Moon, Server, Sun } from "lucide-react"
import { TooltipProvider } from "@/components/ui/overlay"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import BooksPage from "@/pages/BooksPage"
import BookPage from "@/pages/BookPage"
import ProvidersPage from "@/pages/ProvidersPage"
import PricingPage from "@/pages/PricingPage"

/* Tiny hash router: #/ , #/book/<id>, #/providers, #/pricing */
function useRoute() {
  const [hash, setHash] = useState(location.hash || "#/")
  useEffect(() => {
    const f = () => setHash(location.hash || "#/")
    addEventListener("hashchange", f)
    return () => removeEventListener("hashchange", f)
  }, [])
  return hash.slice(1).split("/").filter(Boolean)
}
export const go = (path: string) => { location.hash = path }

function useTheme() {
  const [dark, setDark] = useState(() => {
    try { return localStorage.getItem("theme") === "dark" } catch { return false }
  })
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark)
    try { localStorage.setItem("theme", dark ? "dark" : "light") } catch { /* private mode */ }
  }, [dark])
  return [dark, setDark] as const
}

const NAV = [
  { path: "/", key: "", label: "Books", icon: Library },
  { path: "/providers", key: "providers", label: "Providers", icon: Server },
  { path: "/pricing", key: "pricing", label: "Pricing", icon: CircleDollarSign },
]

export default function App() {
  const route = useRoute()
  const [dark, setDark] = useTheme()
  const section = route[0] || ""
  let page = <BooksPage />
  if (section === "book" && route[1]) page = <BookPage id={decodeURIComponent(route[1])} />
  else if (section === "providers") page = <ProvidersPage />
  else if (section === "pricing") page = <PricingPage />

  return (
    <TooltipProvider>
      <div className="min-h-screen flex">
        <aside className="hidden md:flex w-56 shrink-0 flex-col border-r bg-card">
          <div className="flex items-center gap-2.5 px-5 h-14 border-b">
            <div className="size-8 rounded-lg bg-[#16324a] text-gold grid place-items-center font-naskh text-lg">ف</div>
            <div className="leading-tight">
              <div className="font-semibold text-sm">Book Translator</div>
              <div className="text-xs text-muted-foreground fa" style={{ textAlign: "left" }}>مترجم کتاب</div>
            </div>
          </div>
          <nav className="flex flex-col gap-1 p-3">
            {NAV.map(n => (
              <a key={n.key} href={"#" + n.path}
                className={cn("flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
                  (section === n.key || (n.key === "" && section === "book")) ? "bg-accent text-accent-foreground font-medium" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
                <n.icon className="size-4" /> {n.label}
              </a>
            ))}
          </nav>
          <div className="mt-auto p-4 text-xs text-muted-foreground">
            Translations are for personal study. Publishing needs the rights holders' permission.
          </div>
        </aside>

        <div className="flex-1 min-w-0 flex flex-col">
          <header className="h-14 border-b bg-card/60 backdrop-blur flex items-center gap-3 px-4 md:px-6 sticky top-0 z-30">
            <nav className="flex md:hidden gap-1">
              {NAV.map(n => (
                <Button key={n.key} variant={section === n.key ? "secondary" : "ghost"} size="icon" asChild>
                  <a href={"#" + n.path} aria-label={n.label}><n.icon /></a>
                </Button>
              ))}
            </nav>
            <BookOpen className="size-4 text-muted-foreground hidden md:block" />
            <span className="text-sm text-muted-foreground hidden md:block">English → Persian, typeset like a printed book</span>
            <div className="ml-auto">
              <Button variant="ghost" size="icon" onClick={() => setDark(!dark)} aria-label="Toggle theme">
                {dark ? <Sun /> : <Moon />}
              </Button>
            </div>
          </header>
          <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto">{page}</main>
        </div>
      </div>
      <Toaster richColors position="bottom-right" theme={dark ? "dark" : "light"} />
    </TooltipProvider>
  )
}
