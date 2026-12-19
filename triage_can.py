"""Can-specific triage entrypoint.

Keeps the upstream triage engine intact while overriding stale role-family guidance
and excluding the retired HiringCafe source from scoring.
"""
import triage_agent as agent

agent.ROLE_FAMILIES = (
    "video-editing | short-form-video | creative-producer | video-producer | "
    "ai-producer | ai-video-workflows | post-production | motion-graphics | "
    "creative-production-ops | fractional-contract | adjacent-commercial | other"
)

_original_build_static_prefix = agent.build_static_prefix
_original_load_jobs = agent.load_jobs


def build_static_prefix(profile: str, resume: str) -> str:
    prompt = _original_build_static_prefix(profile, resume)
    prompt = prompt.replace(
        "strong creative-strategy and AI-enabled creative background",
        "strong creative-strategy and AI-enabled creative background",
    )
    prompt += (
        "\n\n=== CAN-SPECIFIC TRIAGE STRATEGY ===\n"
        "- The candidate is based in Istanbul, Turkey and wants a FULL-TIME role as soon as possible; "
        "fully remote is the priority, Istanbul-local roles are acceptable.\n"
        "- Remote eligibility is mandatory. Explicit US-only, UK-only, EU-only or other country-locked roles "
        "(no Turkey/worldwide/contractor/EOR option) should be skip.\n"
        "- Primary targets: video editor (short-form/social, long-form, post-production), creative producer, "
        "video producer, and AI producer / AI video roles (generative video workflows).\n"
        "- Reward credible transferable skills; do not require an exact historical job title.\n"
        "- Prefer strong English-working roles with worldwide, global, EMEA, Europe or contractor-friendly remote access. "
        "Full-time or long-term retainer beats one-off gigs; speed to a paid role matters more than perfection.\n"
        "- Penalize roles that need on-set filming, a local office elsewhere, or a non-English working language.\n"
        "- The decision question is: Is this a realistic route to a full-time paid remote job for this candidate?"
    )
    return prompt


def load_jobs(from_files: bool) -> list[dict]:
    jobs = _original_load_jobs(from_files)
    return [j for j in jobs if str(j.get("ats", "")).lower() != "hiringcafe"]


agent.build_static_prefix = build_static_prefix
agent.load_jobs = load_jobs


if __name__ == "__main__":
    raise SystemExit(agent.main())
