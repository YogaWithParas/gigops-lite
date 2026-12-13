import { CrewStoreProvider } from "@/lib/crew/crew-store"

// Every crew screen shares one store, so a tap on the job screen shows up on
// Today and on Sign and pay without a reload.
export default function CrewLayout({ children }: { children: React.ReactNode }) {
  return (
    <CrewStoreProvider>
      <div className="mx-auto w-full max-w-md">{children}</div>
    </CrewStoreProvider>
  )
}
