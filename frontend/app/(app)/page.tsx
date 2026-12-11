"use client";
import { SalaryCard } from "@/components/overview/SalaryCard";
import { JobsOnlineCard, ResponseIndexCard, VacanciesCard } from "@/components/overview/StatCards";
import { JobDock } from "@/components/overview/JobDock";
import type { Overview } from "@/lib/api";
import { useApi } from "@/lib/useApi";

const EMPTY: Overview = {
  has_data: false,
  jobs_by_seniority: { junior: null, mid: null, senior: null },
  vacancies: { total: null, delta: null, daily: [] },
  response_index: { value: null, offers: null, responses: null },
  salary_trend: [],
};

export default function OverviewPage() {
  const { data } = useApi<Overview>("/overview");
  const o = data ?? EMPTY;
  return (
    <>
      <section className="hero px-4 pb-16 pt-32 md:pl-28 md:pr-10">
        <div className="relative mx-auto grid max-w-[1500px] gap-8 lg:min-h-[420px] lg:grid-cols-[380px_1fr_440px]">
          <div className="flex flex-col justify-between gap-8">
            <h1 className="text-[56px] font-light uppercase leading-[0.95] tracking-tight md:text-[84px]">
              <span className="inline-flex items-center gap-4">
                Your
                <span className="glass hidden rounded-full px-4 py-1.5 text-xs font-normal normal-case tracking-normal sm:inline">AI-powered</span>
              </span>
              <br />Job match
            </h1>
            <SalaryCard data={o.salary_trend} />
          </div>
          <div aria-hidden className="hidden lg:block" />
          <div className="flex flex-col gap-4">
            <JobsOnlineCard data={o.jobs_by_seniority} />
            <div className="grid gap-4 sm:grid-cols-2">
              <ResponseIndexCard data={o.response_index} />
              <VacanciesCard data={o.vacancies} />
            </div>
          </div>
        </div>
      </section>
      <div className="md:pl-24"><JobDock /></div>
    </>
  );
}
