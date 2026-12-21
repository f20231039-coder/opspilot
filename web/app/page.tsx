import { Demo } from "@/components/demo/demo";
import { Footer, Header, Hero, HowItWorks, Proof, Results, Safety, Skills, UseFromAiApp } from "@/components/site/sections";

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-[1180px] px-4 sm:px-6">
      <Header />
      <Hero />
      <Demo />
      <div className="mt-8 space-y-4"><Proof /><Skills /></div>
      <HowItWorks />
      <Results />
      <Safety />
      <UseFromAiApp />
      <Footer />
    </main>
  );
}
