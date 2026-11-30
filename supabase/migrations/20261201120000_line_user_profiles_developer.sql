-- Developer capability + durable self usage tier (feature 024).
-- Backend-only table: web mutates via service role after session checks;
-- Python bot reads via service role.

CREATE TABLE IF NOT EXISTS public.line_user_profiles (
    line_user_id text PRIMARY KEY,
    is_developer boolean NOT NULL DEFAULT false,
    usage_tier text NOT NULL DEFAULT 'free'
        CHECK (usage_tier IN ('free', 'paid')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_line_user_profiles_developer
    ON public.line_user_profiles (is_developer)
    WHERE is_developer = true;

ALTER TABLE public.line_user_profiles ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.line_user_profiles FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.line_user_profiles TO service_role;

-- One-time seed: mark all currently known LINE users as developers.
INSERT INTO public.line_user_profiles (line_user_id, is_developer, usage_tier)
SELECT DISTINCT u.line_user_id, true, 'free'
FROM (
    SELECT line_user_id FROM public.line_auth_identities WHERE line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM public.tenant_chat_members WHERE line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM public.user_usage_summary WHERE line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM public.user_language_preferences WHERE line_user_id IS NOT NULL
    UNION
    SELECT logged_by_line_user_id AS line_user_id
    FROM public.expenses
    WHERE logged_by_line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM public.expenses WHERE line_user_id IS NOT NULL
) AS u
WHERE u.line_user_id IS NOT NULL
  AND btrim(u.line_user_id) <> ''
ON CONFLICT (line_user_id) DO UPDATE
SET is_developer = true,
    updated_at = now();
