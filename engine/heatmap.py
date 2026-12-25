import argparse
import logging
import os
import sys
import pandas as pd
from collections import defaultdict

from rich.console import Console
console = Console()

def generate_heatmap(scan_csv, anomaly_csv, output_path, quiet: bool = False):
    if not quiet:
        console.print("  [dim]Generating Folder Risk Heatmap...[/dim]")
    df = pd.read_csv(scan_csv, dtype=str).fillna("")
    try:
        out = pd.read_csv(anomaly_csv, dtype=str).fillna("")
    except pd.errors.EmptyDataError:
        out = pd.DataFrame()

    if len(out) == 0 and not quiet:
        console.print("  [dim]No anomalies to map. Generating empty heatmap dashboard.[/dim]")

    try:
        import plotly.graph_objects as go
        import textwrap
        import json

        def _compute_treemap_data(sub_df):
            folder_stats = defaultdict(lambda: {"count": 0, "high": 0, "medium": 0, "lowInfo": 0})
            if len(sub_df) > 0:
                for _, r in sub_df.iterrows():
                    f = r.get("folder", "")
                    if pd.isna(f) or not str(f).strip():
                        continue
                    f_str = str(f).strip()
                    sev = r.get("severity", "low")
                    folder_stats[f_str]["count"] += 1
                    if sev == "high": folder_stats[f_str]["high"] += 1
                    elif sev == "medium": folder_stats[f_str]["medium"] += 1
                    else: folder_stats[f_str]["lowInfo"] += 1

            total_count = sum(s["count"] for s in folder_stats.values())
            total_high = sum(s["high"] for s in folder_stats.values())
            total_med = sum(s["medium"] for s in folder_stats.values())
            total_low = sum(s["lowInfo"] for s in folder_stats.values())
            total_score = (total_high * 10) + (total_med * 5) + (total_low * 1)

            ids = ["All Folders"]
            labels = ["All Folders" if total_count > 0 else "All Folders<br>0 anomalies"]
            parents = [""]
            values = [total_score]
            customdata = [["All Folders", total_high, total_med, total_low, total_count]]

            for f, s in folder_stats.items():
                if pd.isna(f) or not f: continue
                score = (s["high"] * 10) + (s["medium"] * 5) + (s["lowInfo"] * 1)
                parts = str(f).replace('\\', '/').split('/')
                basename = parts[-1] if parts[-1] else str(f)
                wrapped = "<br>".join(textwrap.wrap(basename, width=15))
                lbl = f"{wrapped}<br>{s['count']} items<br>Risk: {score}"

                ids.append(f)
                labels.append(lbl)
                parents.append("All Folders")
                values.append(score)
                customdata.append([f, s["high"], s["medium"], s["lowInfo"], s["count"]])

            return {
                "total_anomalies": total_count,
                "critical_high": total_high,
                "folders_affected": len(folder_stats),
                "total_risk": total_score,
                "ids": ids,
                "labels": labels,
                "parents": parents,
                "values": values,
                "customdata": customdata,
                "max_val": max(values) if values else 10,
            }

        # Canonical Project Pixels Engine Roster
        engine_specs = [
            {"key": "all", "label": "All Engines", "short": "All Engines", "color": "#3b82f6"},
            {"key": "E1 Temporal Drift", "label": "E1 Temporal Drift", "short": "E1 Drift", "color": "#06b6d4"},
            {"key": "E2 Filename/EXIF Burst", "label": "E2 Filename/Burst", "short": "E2 Burst", "color": "#f59e0b"},
            {"key": "E3 Geolocation", "label": "E3 Geolocation", "short": "E3 Geo", "color": "#a855f7"},
            {"key": "E4 Folder Structure", "label": "E4 Folder Structure", "short": "E4 Structure", "color": "#10b981"},
            {"key": "E5 Metadata Integrity", "label": "E5 Metadata Integrity", "short": "E5 Integrity", "color": "#ef4444"},
            {"key": "E6 Sequence Break", "label": "E6 Sequence Break", "short": "E6 Sequence", "color": "#ec4899"},
            {"key": "E7 Scattered Dates", "label": "E7 Scattered Dates", "short": "E7 Scattered", "color": "#14b8a6"},
        ]

        # Scan for any additional dynamic engine_ids present in CSV
        if "engine_id" in out.columns:
            csv_engine_ids = sorted(out["engine_id"].dropna().unique().tolist())
            known_keys = {spec["key"] for spec in engine_specs}
            for eid in csv_engine_ids:
                if eid not in known_keys:
                    engine_specs.append({
                        "key": eid,
                        "label": eid,
                        "short": eid[:14],
                        "color": "#94a3b8"
                    })

        # Compute Treemap Datasets for Every Engine
        engine_data = {}
        for spec in engine_specs:
            key = spec["key"]
            if key == "all":
                sub_df = out
            elif "engine_id" in out.columns:
                sub_df = out[out["engine_id"] == key]
            else:
                sub_df = out.iloc[0:0]

            dataset = _compute_treemap_data(sub_df)
            dataset["label"] = spec["label"]
            dataset["short"] = spec["short"]
            dataset["color"] = spec["color"]
            engine_data[key] = dataset

        all_stats = engine_data["all"]

        # --- 1. Initial Treemap for All Engines ---
        fig_tree = go.Figure(go.Treemap(
            ids=all_stats["ids"],
            labels=all_stats["labels"],
            parents=all_stats["parents"],
            values=all_stats["values"],
            customdata=all_stats["customdata"],
            branchvalues="total",
            marker=dict(
                colors=all_stats["values"],
                colorscale=[[0, '#4285F4'], [0.5, '#FBBC05'], [1.0, '#EA4335']],
                cmin=0,
                cmax=all_stats["max_val"],
                line=dict(width=1.5, color="rgba(10,13,18,0.85)"),
                colorbar=dict(
                    title=dict(text="Severity Density", font=dict(color="#f8fafc", family="Inter, sans-serif")),
                    tickfont=dict(color="rgba(255,255,255,0.7)", family="Inter, sans-serif")
                )
            ),
            textinfo="label",
            textfont=dict(family="Inter, sans-serif"),
            hoverlabel=dict(
                bgcolor="#181d27",
                bordercolor="rgba(255,255,255,0.2)",
                font=dict(color="#f8fafc", family="Inter, sans-serif", size=12)
            ),
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Total Anomalies: %{customdata[4]}<br>"
                "Risk Score (Size): %{value}<br>"
                "Density (Color): %{color:.1f}/10<br>"
                "High: %{customdata[1]} | Medium: %{customdata[2]} | Low: %{customdata[3]}<extra></extra>"
            ),
            pathbar=dict(
                visible=True,
                textfont=dict(color="#f8fafc", family="Inter, sans-serif", size=13)
            )
        ))
        fig_tree.update_layout(
            margin=dict(t=10, l=10, r=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="rgba(255,255,255,0.75)", family="Inter, sans-serif"),
            autosize=True
        )

        # --- Generate HTML with custom div_id ---
        tree_html = fig_tree.to_html(
            full_html=False, 
            include_plotlyjs='cdn', 
            div_id='heatmap-plot',
            default_height='100%', 
            default_width='100%',
            config={'responsive': True, 'displayModeBar': False}
        )

        # Build Interactive Engine Filter Pills HTML
        pills_html = []
        for spec in engine_specs:
            key = spec["key"]
            d = engine_data.get(key, {})
            count = d.get("total_anomalies", 0)
            is_active = " active" if key == "all" else ""
            color = spec["color"]
            label = spec["label"]
            short = spec["short"]
            btn = (
                f'<button class="engine-filter-btn{is_active}" data-engine="{key}" '
                f'title="Filter heatmap to {label} ({count:,} anomalies)">'
                f'<span class="engine-dot" style="background-color: {color}; color: {color};"></span>'
                f'<span class="engine-name">{short}</span>'
                f'<span class="engine-badge">{count:,}</span>'
                f'</button>'
            )
            pills_html.append(btn)
        engine_pills_html = "\n".join(pills_html)
        engine_data_json = (
            json.dumps(engine_data)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029")
        )

        templates_dir = os.path.join(os.path.dirname(__file__), "templates")
        template_path = os.path.join(templates_dir, "heatmap", "heatmap.html")
        if not os.path.exists(template_path):
            template_path = os.path.join(templates_dir, "heatmap", "report.html")
        if not os.path.exists(template_path):
            template_path = os.path.join(templates_dir, "heatmap.html")

        heatmap_css = os.path.join(templates_dir, "heatmap", "style.css")
        if not os.path.exists(heatmap_css):
            heatmap_css = os.path.join(templates_dir, "heatmap", "css", "heatmap.css")

        css_content = ""
        if os.path.exists(heatmap_css):
            with open(heatmap_css, "r", encoding="utf-8") as f:
                css_content = f.read()
        else:
            common_vars = os.path.join(templates_dir, "common", "variables.css")
            common_glass = os.path.join(templates_dir, "common", "glassmorphism.css")
            if os.path.exists(common_vars) and os.path.exists(common_glass):
                with open(common_vars, 'r', encoding='utf-8') as f_vars, open(common_glass, 'r', encoding='utf-8') as f_glass:
                    css_content = f_vars.read() + '\n' + f_glass.read()
            else:
                legacy_css = os.path.join(templates_dir, "anomaly_style.css")
                if os.path.exists(legacy_css):
                    with open(legacy_css, "r", encoding="utf-8") as f:
                        css_content = f.read()

        dashboard_html = ""
        if os.path.exists(template_path) and css_content:
            with open(template_path, "r", encoding="utf-8") as f:
                dashboard_html = f.read()

            dashboard_html = dashboard_html.replace("__STYLE_CSS__", css_content)
            dashboard_html = dashboard_html.replace("__TOTAL_FILES__", f"{len(df):,}")
            dashboard_html = dashboard_html.replace("__TOTAL_FOLDERS__", f"{df['folder'].nunique():,}")
            dashboard_html = dashboard_html.replace("__TOTAL_ANOMALIES__", f"{all_stats['total_anomalies']:,}")
            dashboard_html = dashboard_html.replace("__CRITICAL_ANOMALIES__", f"{all_stats['critical_high']:,}")
            dashboard_html = dashboard_html.replace("__FOLDERS_AFFECTED__", f"{all_stats['folders_affected']:,}")
            dashboard_html = dashboard_html.replace("__TOTAL_RISK__", f"{all_stats['total_risk']:,}")
            dashboard_html = dashboard_html.replace("__PULSE_DISPLAY__", 'block' if all_stats['critical_high'] > 0 else 'none')
            dashboard_html = dashboard_html.replace("__ENGINE_PILLS_HTML__", engine_pills_html)
            dashboard_html = dashboard_html.replace("__ENGINE_DATA_JSON__", engine_data_json)
            dashboard_html = dashboard_html.replace("__TREE_HTML__", tree_html)
        else:
            dashboard_html = "<h2>Error: heatmap.html or style.css missing in templates folder.</h2>"

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(dashboard_html)

        if not quiet:
            console.print(f"  [bold green]\\[SUCCESS][/] Interactive heatmap saved to [cyan]{output_path}[/cyan]")

    except ImportError:
        console.print("  [red]Could not generate interactive heatmap. 'plotly' is not installed.[/red]")
        raise
    except Exception as e:
        console.print(f"  [red]Failed to generate heatmap: {e}[/red]")
        raise

def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--scan-file", required=True, help="Scan CSV file")
    p.add_argument("--anomaly-file", required=True, help="Anomaly report CSV file")
    p.add_argument("-o", "--output", required=True, help="Output HTML file")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress informational console output")
    return p.parse_args()

if __name__ == "__main__":
    args = parse_args()
    generate_heatmap(args.scan_file, args.anomaly_file, args.output, quiet=args.quiet)
