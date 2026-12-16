// The crew screens use a narrow, phone-width column even on a big screen.
// Their shared data comes from DemoStoreProvider in the root layout.
export default function CrewLayout({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto w-full max-w-md">{children}</div>
}
