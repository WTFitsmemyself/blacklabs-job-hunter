"use client";
import { useCallback, useEffect, useState } from "react";
import { PageHeader } from "@/components/shell/PageHeader";
import { PreferencesForm } from "@/components/profile/PreferencesForm";
import { ProfileForm } from "@/components/profile/ProfileForm";
import { ResumeCard } from "@/components/profile/ResumeCard";
import { api } from "@/lib/api";
import type { PreferencesData, ProfileResponse } from "@/lib/api";

export default function ProfilePage() {
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [prefs, setPrefs] = useState<PreferencesData | null>(null);
  const [version, setVersion] = useState(0);

  const reloadProfile = useCallback(async () => {
    try {
      const next = await api<ProfileResponse>("/profile");
      setProfile((cur) => {
        const changed = !cur || cur.exists !== next.exists || cur.source_resume_id !== next.source_resume_id;
        if (changed) setVersion((v) => v + 1);
        return changed ? next : cur;
      });
    } catch {}
  }, []);
  useEffect(() => {
    reloadProfile();
    api<PreferencesData>("/preferences").then(setPrefs).catch(() => {});
  }, [reloadProfile]);

  return (
    <>
      <PageHeader title="My Profile" blurb="Your resume, skills and job preferences. Edit anything the AI got wrong." />
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10 md:pl-28 md:pr-10">
        <ResumeCard profileSourceId={profile?.source_resume_id ?? null} onApplied={reloadProfile} />
        <ProfileForm remote={profile} version={version} />
        <PreferencesForm remote={prefs} />
      </div>
    </>
  );
}
