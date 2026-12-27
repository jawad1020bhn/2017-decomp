/*
 * pes17_swiss_overlay.h — Native In-Game D3D9 Overlay for PES 2017 Swiss UCL
 *
 * Renders the full 36-team UEFA Champions League League Phase table
 * (1-18 left, 19-36 right — all 36 clubs visible at once!) and the
 * Knockout Phase Play-offs bracket directly inside PES 2017's backbuffer.
 *
 * Zero external DLLs (pure d3d9 + gdi32, no d3dx9_43.dll, no ReShade).
 * Zero match-time FPS cost when hidden (single branch in Present).
 *
 * Cycle modes via overlay_toggle_vk (default: Tab):
 *   0 = Hidden
 *   1 = League Phase 36-team Table
 *   2 = Swiss Schedule & Results (MD1-MD8; Left/Right arrows switch MD)
 *   3 = Knockout Phase Play-offs & R16 Qualifiers
 */

#ifndef PES17_SWISS_OVERLAY_H
#define PES17_SWISS_OVERLAY_H

#ifdef _WIN32

#include "swiss_core.h"

#define SWISS_OVERLAY_HIDDEN   0
#define SWISS_OVERLAY_TABLE    1
#define SWISS_OVERLAY_SCHEDULE 2
#define SWISS_OVERLAY_PLAYOFFS 3
#define SWISS_OVERLAY_MODES    4

typedef void (*SwissOverlayLogFn)(const char *fmt, ...);

/* Install Present/Reset hooks on d3d9.dll. Safe / fail-closed. */
int  swiss_overlay_init(SwissOverlayLogFn log_fn);

/* Restore Present/Reset hooks and free GPU/GDI resources. */
void swiss_overlay_shutdown(void);

/* Set visible mode (SWISS_OVERLAY_*). */
void swiss_overlay_set_mode(int mode);
int  swiss_overlay_get_mode(void);
void swiss_overlay_cycle_mode(void);
void swiss_overlay_step_md(int delta);

/* Mark the cached texture dirty so the next Present re-rasterizes it. */
void swiss_overlay_update_state(const SwissState *st);

#endif /* _WIN32 */
#endif /* PES17_SWISS_OVERLAY_H */
