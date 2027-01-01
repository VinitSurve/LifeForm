-- LIFEFORM Minimal Account Metadata Migration
-- PRIVACY RULE: Never store medical PDFs, lab results, raw clinical measurements,
-- or sensitive health records in Supabase public tables or Supabase Storage.
-- Health records remain encrypted locally on the user's device.

create table if not exists public.account_preferences (
    user_id uuid primary key references auth.users(id) on delete cascade,
    preferred_language text not null default 'en',
    measurement_unit_system text not null default 'metric' check (measurement_unit_system in ('metric', 'imperial')),
    consent_local_analytics boolean not null default false,
    consent_ai_explanations boolean not null default false,
    consent_updated_at timestamptz,
    deletion_requested_at timestamptz,
    created_at timestamptz not null default timezone('utc', now()),
    updated_at timestamptz not null default timezone('utc', now())
);

alter table public.account_preferences enable row level security;

create policy "Users can view own preferences"
    on public.account_preferences for select
    using (auth.uid() = user_id);

create policy "Users can insert own preferences"
    on public.account_preferences for insert
    with check (auth.uid() = user_id);

create policy "Users can update own preferences"
    on public.account_preferences for update
    using (auth.uid() = user_id)
    with check (auth.uid() = user_id);

create policy "Users can delete own preferences"
    on public.account_preferences for delete
    using (auth.uid() = user_id);
