"""Single navigation registry and track chart palette helpers for the Admin UI."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib


@dataclass(frozen=True)
class NavItem:
    """Declarative navigation entry for the Admin sidebar."""

    key: str
    label: str
    url: str
    icon: str
    group: str = "menu"  # "menu" | "settings"
    feature_flag: str | None = None
    children: tuple[NavItem, ...] = field(default_factory=tuple)


ADMIN_NAV_ITEMS: tuple[NavItem, ...] = (
    NavItem(key="dashboard", label="Dashboard", url="/admin", icon="layout-dashboard", group="menu"),
    NavItem(key="candidates", label="Candidates", url="/admin/candidates", icon="users", group="menu"),
    NavItem(key="analytics", label="Analytics", url="/admin/analytics", icon="bar-chart-3", group="menu"),
    NavItem(key="questions", label="Question Bank", url="/admin/questions", icon="book-open", group="menu"),
    NavItem(key="guard", label="Track Guard", url="/admin/guard", icon="shield-check", group="menu"),
    NavItem(key="skills", label="Skills and Tags", url="/admin/skills", icon="tags", group="menu"),
    NavItem(key="jobs", label="Background Jobs", url="/admin/jobs", icon="cpu", group="menu"),
    NavItem(key="system_health", label="System Health", url="/admin/system-health", icon="activity", group="menu"),
    NavItem(
        key="practical",
        label="Practical",
        url="/admin/practical",
        icon="clipboard-check",
        group="menu",
        feature_flag="enable_practical_queue",
    ),
    NavItem(key="settings", label="Settings", url="/admin/settings", icon="settings", group="settings"),
    NavItem(key="help", label="Help and Support", url="/admin/help", icon="help-circle", group="settings"),
)

CHART_PALETTE_TOKENS: tuple[str, ...] = (
    "var(--chart-blue)",
    "var(--chart-mint)",
    "var(--chart-violet)",
    "var(--chart-pink)",
    "var(--chart-amber)",
)

CHART_PALETTE_HEX: tuple[str, ...] = (
    "#2F6BFF",
    "#10B981",
    "#8B5CF6",
    "#EC4899",
    "#F59E0B",
)


def get_admin_nav(
    active_key: str = "dashboard",
    feature_flags: dict[str, bool] | None = None,
) -> dict[str, list[dict[str, object]]]:
    """Return grouped sidebar nav items with active state and feature-flag filtering."""
    flags = feature_flags or {}
    menu: list[dict[str, object]] = []
    settings_grp: list[dict[str, object]] = []
    for item in ADMIN_NAV_ITEMS:
        if item.feature_flag and not flags.get(item.feature_flag, False):
            continue
        entry = {
            "key": item.key,
            "label": item.label,
            "url": item.url,
            "icon": item.icon,
            "active": item.key == active_key,
            "children": [
                {
                    "key": ch.key,
                    "label": ch.label,
                    "url": ch.url,
                    "icon": ch.icon,
                    "active": ch.key == active_key,
                }
                for ch in item.children
            ],
        }
        if item.group == "settings":
            settings_grp.append(entry)
        else:
            menu.append(entry)
    return {"menu": menu, "settings": settings_grp}


def get_track_chart_color(track_key: str, index: int | None = None) -> str:
    """Assign a deterministic chart palette color for any registered track."""
    if index is not None and 0 <= index < len(CHART_PALETTE_HEX):
        return CHART_PALETTE_HEX[index]
    digest = int(hashlib.sha256(track_key.encode("utf-8")).hexdigest(), 16)
    return CHART_PALETTE_HEX[digest % len(CHART_PALETTE_HEX)]
