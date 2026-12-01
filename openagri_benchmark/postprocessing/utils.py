import os
from pathlib import Path
import datetime
import json


from matplotlib.patches import Patch
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns



from openagri_benchmark.conf import (
    POSTPROCESSING_INPUT_DIR,
    POSTPROCESSING_TASK_PROFILES_DIR,
    POSTPROCESSING_IMGS_DIR,
)

# ---------- Font sizes (bumped for paper legibility) ----------
FS_TITLE  = 24      # axes title
FS_LABEL  = 22      # axis labels
FS_TICK   = 20      # tick labels
FS_LEGEND = 20      # legend entries + legend title
FS_ANNOT  = 20      # mean annotations on violins



def read_benchmark_results(eval_name):
    result_dict = {}

    for setup_dir_path in Path(POSTPROCESSING_INPUT_DIR).iterdir():
        setup_name = setup_dir_path.name
        setup_result_dict = {}
        if setup_dir_path.is_dir():
            for dir_path in Path(setup_dir_path).iterdir():
                dir_name = dir_path.name
                # Extract workload type (low, medium, high)
                workload = dir_name.split('_')[-2]  # second last part

                # Extract evaluation name and service name
                after_eval = dir_name.split(f'{eval_name}.')[1]

                service_name = after_eval.split('_')[0]

                # Extract timestamp
                timestamp = dir_name.split('_')[-1]  # second last part

                # Read JSON files
                result_file = dir_path / 'result.json'
                stats_file = dir_path / 'stats.json'

                with open(result_file, 'r') as f:
                    result_content = json.load(f)

                with open(stats_file, 'r') as f:
                    stats_content = json.load(f)

                # Build nested dictionary
                setup_result_dict.setdefault(workload, {})
                setup_result_dict[workload].setdefault(service_name, {})


                setup_result_dict[workload][service_name][timestamp] = {
                    'result': result_content,
                    'stats': stats_content,
                }
            result_dict[setup_name] = setup_result_dict

    return result_dict
#

    # [
    #     ('cloud', 'Intel-S9200WK-112-cores-VM-32-CPU'),
    #     ('edge', 'RaspberryPi4b-4gb')
    # ],

def prepare_evals_dataframe(raw_results, setup_devices):
    data = []

    setup_devices_dict = {s: d for s, d in setup_devices}
    for setup, workloads in raw_results.items():
        device_profile = get_device_energy_profile(setup_devices_dict[setup])
        total_cpus = device_profile['cpus']
        for workload, services in workloads.items():
            for service_name, evaluations in services.items():
                for eval_key, eval_data in evaluations.items():
                    result = eval_data['result']
                    eval_id = result['id']

                    for task_name, task_data in result[service_name]['tasks'].items():
                        s_container_name, db_container_name = (None, None)
                        if len(task_data['stats']) == 0:
                            task_data['stats'] = fix_empty_stats(eval_data['stats'], task_data['start_timestamp'], task_data['end_timestamp'])
                        for c_i, c_name in enumerate(task_data['stats'].keys()):
                            if c_name.endswith('_db'):
                                db_container_name = c_name
                            else:
                                s_container_name = c_name
                        if s_container_name is None:
                            print(workload, service_name,task_name)
                            print(task_data['stats'])
                            continue

                        s_cpu = task_data['stats'][s_container_name]['cpu_avg'] / total_cpus
                        s_mem = task_data['stats'][s_container_name]['mem_avg']
                        db_cpu = task_data['stats'][db_container_name]['cpu_avg'] / total_cpus
                        db_mem = task_data['stats'][db_container_name]['mem_avg']

                        t_cpu = min(s_cpu + db_cpu, 100)
                        t_mem = min(s_mem + db_mem, 100)

                        task_name_clean = task_name.replace('generate_and_wait_', '')
                        task_name_clean = task_name_clean.replace('get_locations_by_coordinates', 'get_locations_by_coord')
                        row = {
                            'setup': setup,
                            'workload': workload,
                            'service': service_name,
                            'eval_id': eval_id,
                            'task': task_name_clean,
                            'RTT_AVG': task_data['request_times_avg'],
                            # 'RTT_STD': task_data['request_times_std'],
                            'P99_RTT': task_data['request_times_p99'],
                            'T_CPU': t_cpu,
                            'T_MEM': t_mem,
                            'S_CPU%': s_cpu,
                            'S_MEM%': s_mem,
                            'DB_CPU%': db_cpu,
                            'DB_MEM%': db_mem,
                            'energy': None
                        }
                        data.append(row)

    df = pd.DataFrame(data)
    return df


def fix_empty_stats(all_stats, start_timestamp, end_timestamp):
    # Sort timestamps
    start_dt = datetime.datetime.fromisoformat(start_timestamp)
    end_dt = datetime.datetime.fromisoformat(end_timestamp)
    target_dt = start_dt + ((end_dt - start_dt) / 2)

    period_stats = {}
    prev_dt = None
    prev_stats = None
    for key, stats in all_stats.items():
        dt = datetime.datetime.fromisoformat(key)
        if start_dt <= dt:
            period_stats[target_dt.isoformat()] = _interpolate_stats(
                target_dt=target_dt,
                prev_dt=prev_dt,
                prev_stats=prev_stats,
                next_dt=dt,
                next_stats=stats
            )

        prev_dt = dt
        prev_stats = stats


    return _re_calculate_stats(period_stats)

def _interpolate_stats(target_dt, prev_dt, prev_stats, next_dt, next_stats):
    ratio = (target_dt - prev_dt) / (next_dt - prev_dt)
    prev_by_id = {stat["Container"]: stat for stat in prev_stats}
    next_by_id = {stat["Container"]: stat for stat in next_stats}

    stats = []
    # go from next, since makes sense to have more new containers in future than pass...
    for container_id, c_next_stat in next_by_id.items():
        if container_id in prev_by_id:
            c_prev_stat = prev_by_id[container_id]

            prev_cpu = float(c_prev_stat['CPUPerc'].rstrip('%'))
            next_cpu = float(c_next_stat['CPUPerc'].rstrip('%'))
            prev_mem = float(c_prev_stat['MemPerc'].rstrip('%'))
            next_mem = float(c_next_stat['MemPerc'].rstrip('%'))
            container_name = c_next_stat.get('Name', '--')

            cpu_interp = prev_cpu + ((next_cpu - prev_cpu) * ratio)
            mem_interp = prev_mem + ((next_mem - prev_mem) * ratio)
            interpolated = {
                "Container": container_id,
                "Name": container_name,
                "CPUPerc": f"{cpu_interp:.2f}%",
                "MemPerc": f"{mem_interp:.2f}%",
                "Interpolated": True,
            }
            stats.append(interpolated)

    return stats

def _re_calculate_stats(stats):
    if len(stats) == 0:
        return {}
    records = []
    container_names_map = {}
    has_interpolated = False
    for timestamp, containers in stats.items():
        for container in containers:
            records.append({
                'timestamp': timestamp,
                'container': container.get('Container'),
                'cpu': min(100, float(container.get('CPUPerc').rstrip('%'))),
                'mem': min(100, float(container.get('MemPerc').rstrip('%'))),
                'interp': container.get('Interpolated', False),
            })
            if container.get('Interpolated'):
                has_interpolated = True
            if container.get('Name') != '--':
                clean_name = container.get('Name').split('-')[-2]
                container_names_map[container.get('Container')] = clean_name

    # Convert to DataFrame
    df = pd.DataFrame(records)
    df['name'] = df['container'].map(container_names_map)

    # Group by container and calculate stats
    result = {}
    for container_name, group in df.groupby('name'):
        result[container_name] = {
            'cpu_avg': group['cpu'].mean(),
            'cpu_std': group['cpu'].std(),
            'mem_avg': group['mem'].mean(),
            'mem_std': group['mem'].std(),
            'count': len(group),
            'interp': has_interpolated,
        }

    return result


def plot_resource(df, setup, y_limit=False):
    """
    Plot stacked CPU and memory bars per task, grouped by service.
    One row per service: left column = CPU, right column = memory.

    Each workload's figure is saved as
        POSTPROCESSING_IMGS_DIR/detailed_resource_{setup}_{workload}.png
    """
    df = df[df['setup'] == setup]
    # Aggregate means for CPU and memory
    cpu_agg = df.groupby(['workload', 'service', 'task'])[['S_CPU%', 'DB_CPU%']].mean().reset_index()
    mem_agg = df.groupby(['workload', 'service', 'task'])[['S_MEM%', 'DB_MEM%']].mean().reset_index()

    # Filename-safe setup token (reused for every workload)
    setup_token = (str(setup).lower()
                   .replace(' ', '_')
                   .replace('/', '_')
                   .replace('\\', '_'))

    for workload in ['low', 'medium', 'high']:
        if workload not in cpu_agg['workload'].unique():
            continue
        cpu_wl = cpu_agg[cpu_agg['workload'] == workload]
        mem_wl = mem_agg[mem_agg['workload'] == workload]
        services = cpu_wl['service'].unique()
        n_services = len(services)

        # 2 columns: CPU left, memory right; sharey per column
        fig, axes = plt.subplots(n_services, 2,
                                 figsize=(10, 5 * n_services),
                                 sharey='col')
        # axes is 2D: axes[row, 0] = CPU, axes[row, 1] = memory

        for i, service in enumerate(services):
            # --- CPU subplot (left) ---
            cpu_data = cpu_wl[cpu_wl['service'] == service]
            ax_cpu = axes[i, 0]
            ax_cpu.bar(cpu_data['task'], cpu_data['S_CPU%'],
                       label='Service CPU', color='darkorange')
            ax_cpu.bar(cpu_data['task'], cpu_data['DB_CPU%'],
                       bottom=cpu_data['S_CPU%'], label='DB CPU', color='steelblue')
            ax_cpu.set_title(f'{service} CPU')
            ax_cpu.set_ylabel('Avg CPU %')
            ax_cpu.tick_params(axis='x', rotation=90)
            if not y_limit:
                y_limit = 100
            ax_cpu.set_ylim(0, y_limit)

            # --- Memory subplot (right) ---
            mem_data = mem_wl[mem_wl['service'] == service]
            ax_mem = axes[i, 1]
            ax_mem.bar(mem_data['task'], mem_data['S_MEM%'],
                       label='Service MEM', color='lightgreen')
            ax_mem.bar(mem_data['task'], mem_data['DB_MEM%'],
                       bottom=mem_data['S_MEM%'], label='DB MEM', color='darkgreen')
            ax_mem.set_title(f'{service} MEM')
            ax_mem.set_ylabel('Avg MEM % (Axis zoomed in)')
            ax_mem.tick_params(axis='x', rotation=90)


        # Unified legend for all four components
        legend_elements = [
            Patch(facecolor='darkorange', label='Service CPU'),
            Patch(facecolor='steelblue',   label='DB CPU'),
            Patch(facecolor='lightgreen',  label='Service MEM'),
            Patch(facecolor='darkgreen',   label='DB MEM')
        ]
        fig.legend(handles=legend_elements, loc='lower center', ncol=4)
        fig.suptitle(f'{setup.capitalize()} Resource Usage – Workload: {workload.capitalize()}', fontsize=14, weight='bold')
        plt.tight_layout()
        # ---- Move legend below the x-axis labels ----
        sns.move_legend(
            fig,
            loc="lower center",
            bbox_to_anchor=(0.5, -0.01),
            # title="Deployment Setup",
            frameon=True,
            ncol=4,
        )
        plt.subplots_adjust(top=0.95)

        # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
        fname = os.path.join(
            POSTPROCESSING_IMGS_DIR,
            f"detailed_resource_{setup_token}_{workload}.png",
        )
        fig.savefig(fname, bbox_inches='tight', dpi=300)

        plt.show()



def plot_p99_rtt(df, setup=''):
    """
    Plot P99 RTT (request round trip time) bars per task, grouped by service,
    with the average RTT (RTT_AVG) overlaid as a horizontal line + value per bar.
    One row per service.

    Each workload's figure is saved as
        POSTPROCESSING_IMGS_DIR/detailed_p99_rtt_{setup}_{workload}.png
    """
    df = df[df['setup'] == setup]

    # Aggregate mean P99 RTT and mean RTT_AVG per workload/service/task
    rtt_agg = (df.groupby(['workload', 'service', 'task'])[['P99_RTT', 'RTT_AVG']]
                 .mean()
                 .reset_index())

    # Filename-safe setup token (reused for every workload)
    setup_token = (str(setup).lower()
                   .replace(' ', '_')
                   .replace('/', '_')
                   .replace('\\', '_'))

    for workload in ['low', 'medium', 'high']:
        if workload not in rtt_agg['workload'].unique():
            continue

        rtt_wl = rtt_agg[rtt_agg['workload'] == workload]
        services = rtt_wl['service'].unique()
        n_services = len(services)

        fig, axes = plt.subplots(n_services, 1,
                                 figsize=(10, 5 * n_services),
                                 sharey=True)
        # Make sure axes is always iterable (single-service case)
        axes = np.atleast_1d(axes)

        for i, service in enumerate(services):
            rtt_data = rtt_wl[rtt_wl['service'] == service].reset_index(drop=True)
            ax = axes[i]

            # Plot P99 RTT as bars
            bars = ax.bar(rtt_data['task'], rtt_data['P99_RTT'],
                          color='coral', edgecolor='darkred', linewidth=0.5,
                          label='P99 RTT', zorder=2)

            ax.set_yscale('log')

            # Value labels on top of bars (only for non-zero values)
            for j, v in enumerate(rtt_data['P99_RTT']):
                if v > 0:
                    ax.text(j, v * 1.1, f'{v:.3f}',
                            ha='center', va='bottom', fontsize=9, zorder=5)

            # Overlay average RTT as a horizontal line across each bar
            has_avg = 'RTT_AVG' in rtt_data.columns
            if has_avg:
                for j, avg in enumerate(rtt_data['RTT_AVG']):
                    if avg is None or not np.isfinite(avg) or avg <= 0:
                        continue
                    bar_width = bars[j].get_width()
                    x_left = j - bar_width / 2
                    x_right = j + bar_width / 2
                    # Horizontal line at the average value
                    ax.hlines(y=avg, xmin=x_left, xmax=x_right,
                              color='navy', linewidth=2, zorder=4)
                    # Small end-caps to make it look like an avg marker
                    cap = bar_width * 0.06
                    ax.vlines(x=[x_left, x_right],
                              ymin=avg * 0.95, ymax=avg * 1.05,
                              color='navy', linewidth=1.5, zorder=4)
                    # Value label just below the line (avg ≤ p99, so this sits inside the bar)
                    ax.text(j, avg * 0.85, f'{avg:.3f}',
                            ha='center', va='top', fontsize=8,
                            color='navy', weight='bold', zorder=6)

            # Legend (add a proxy handle for the avg line if it exists)
            handles, labels = ax.get_legend_handles_labels()
            if has_avg:
                from matplotlib.lines import Line2D
                handles.append(Line2D([0], [0], color='navy', linewidth=2))
                labels.append('Avg RTT')
            ax.legend(handles, labels, loc='upper right', fontsize=8)

            ax.set_title(f'{service} - P99 RTT (with avg)')
            ax.set_ylabel('RTT (s)')
            ax.tick_params(axis='x', rotation=90)
            ax.grid(axis='y', alpha=0.3, linestyle='--')

            ax.set_ylim(bottom=0.0001, top=80)

        fig.suptitle(f'{setup.capitalize()} P99 Request Round Trip Time – Workload: {workload.capitalize()}',
                     fontsize=14, weight='bold')
        plt.tight_layout()
        plt.subplots_adjust(top=0.95)

        # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
        fname = os.path.join(
            POSTPROCESSING_IMGS_DIR,
            f"detailed_p99_rtt_{setup_token}_{workload}.png",
        )
        fig.savefig(fname, bbox_inches='tight', dpi=300)

        plt.show()


def plot_p99_rtt_distribution_violin(df, setup, export=False):
    """
    Plot P99 RTT distribution using violin plots for all services in a single plot.
    Shows the full distribution of P99 RTT values per service.

    Y-axis upper limit is fixed to the global P99_RTT max across ALL setups
    present in the passed-in `df` — so plots for different setups share
    identical y-axis scaling.

    Font sizes match plot_resource_dist_combined (paper-tuned).

    Each workload's figure is saved as
        POSTPROCESSING_IMGS_DIR/{setup}_p99_rtt_dist_{workload}.png
    """
    # --- Global upper limit, computed BEFORE filtering by setup ---
    workload_upper = df['P99_RTT'].max()

    df = df[df['setup'] == setup]
    all_services = sorted(df['service'].unique())

    for workload in ['low', 'medium', 'high']:
        if workload not in df['workload'].unique():
            continue
        df_wl = df[df['workload'] == workload]

        # Create figure
        fig, ax = plt.subplots(figsize=(12, 7))

        # Get services and prepare data
        services = all_services
        data_for_violin = []
        positions = []

        # Collect data for each service
        for i, service in enumerate(services):
            service_data = df_wl[df_wl['service'] == service]['P99_RTT'].dropna()
            if len(service_data) > 0:
                data_for_violin.append(service_data.values)
                positions.append(i)

        # Create violin plot
        parts = ax.violinplot(data_for_violin, positions=positions,
                            showmeans=True, showmedians=True,
                            showextrema=True, widths=0.7)

        # Customize violin plot colors
        for i, pc in enumerate(parts['bodies']):
            pc.set_facecolor(plt.cm.Set3(i / len(parts['bodies'])))
            pc.set_alpha(0.7)
            pc.set_edgecolor('black')
            pc.set_linewidth(0.5)

        # Annotate the mean value on each violin
        for pos, data in zip(positions, data_for_violin):
            median_val = np.mean(data)
            ax.text(pos, median_val, f'{median_val:.3f}',
                    ha='center', va='bottom', fontsize=FS_ANNOT,
                    color='darkblue', fontweight='bold')

        upper = workload_upper * 1.15  # 15% headroom above the highest violin
        # Set labels and title
        ax.set_xticks(positions)
        ax.set_xticklabels(services, rotation=45, ha='right',
                           fontsize=FS_TICK)
        # ax.set_ylabel(f'P99 RTT (s) – log scale (0 to {upper:.3g})',
        ax.set_ylabel(f'P99 RTT (s) – log scale',
                      fontsize=FS_LABEL)
        ax.tick_params(axis='y', labelsize=FS_TICK)
        if not export:
            ax.set_title(
                f'{setup.capitalize()}: P99 RTT Distribution by Service – '
                f'Workload: {workload.capitalize()}',
                weight='bold', fontsize=FS_TITLE,
            )
        ax.grid(axis='y', alpha=0.3, linestyle='--')

        # Use log scale if data spans multiple orders of magnitude
        ax.set_yscale('log')

        if upper is not None and np.isfinite(upper) and upper > 0:
            ax.set_ylim(top=upper)

        plt.tight_layout()

        # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
        setup_token = (str(setup).lower()
                       .replace(' ', '_')
                       .replace('/', '_')
                       .replace('\\', '_'))
        fname = os.path.join(
            POSTPROCESSING_IMGS_DIR,
            f"p99_rtt_dist_{setup_token}_{workload}.png",
        )
        fig.savefig(fname, bbox_inches='tight')

        plt.show()

def create_tasks_energy_profile(df_eval, setup_devices):
    profile = {}
    for setup, device_name in setup_devices:
        device_profile = get_device_energy_profile(device_name)
        total_cpus = device_profile['cpus']
        tasks = {}
        setup_df = df_eval[df_eval['setup'] == setup]
        for _, row in setup_df.iterrows():
            total_cpu_perc = (row['S_CPU%'] + row['DB_CPU%'])
            energy = row['energy']
            if pd.isna(row['energy']):
                energy = energy_from_cpu_estimation(device_profile, total_cpu_perc)

            task_profile = {
                'rtt': row['RTT_AVG'],
                # 'rtt_std': row['RTT_STD'],
                'energy': energy
            }

            tasks.setdefault(
                row['workload'], {}
            ).setdefault(
                row['service'], {}
            ).setdefault(
                row['task'], task_profile
            )

        profile[setup] = {
            'tasks': tasks,
            'meta': {
                'device_id': device_profile['id'],
                'iddle_energy': device_profile['p_idle'],
                'max_energy': device_profile['p_max'],
                'cpus': total_cpus
            }
        }
    return profile


def get_device_energy_profile(profile_id):
    """
    (Dinita et al 2013) (Lin et al., 2018) have
    P_max = 239 W/hour (full load)
    P_idle = 124 W/hour (baseline)

    more recent rack servers have better energy usage, like the powerEdge R7715 for instance.
    Intel-S9200WK-112-cores-VM-32-CPU is the profile that best matches our cloud server setup
    """
    # 32CPU and 128GB RAM

    profiles = {
        'PowerEdge-R7715-320-threads-VM-32-CPU': {
            'id': 'PowerEdge-R7715-320-threads-VM-32-CPU',
            'p_max': 134,
            'p_idle': 70
        },
        'Intel-S9200WK-112-cores-VM-32-CPU': { #intells S920WK public tech specs pdf document. https://cdrdv2-public.intel.com/841193/intel-server-system-s9200wk-tps.pdf
            'id': 'Intel-S9200WK-112-cores-VM-32-CPU',
            'p_max': 209.94, # 32 CPUs as 28% of the total max cpu usage energy consumption of 320.30w
            'p_idle': 165.8,
            'cpus': 32,
        },
        'Cloud-Dinita et al 2013': {
            'id': 'Dinita et al 2013',
            'p_max': 239,
            'p_idle': 124
        },
        'Rpi4Test': {
            'id': 'Rpi4Test',
            'p_max': 12,
            'p_idle': 2
        },
        'RaspberryPi4b-4gb': {
             # Raspberry Pi 4 Model B, Quad-core Cortex-A72 (ARM v8) 64-bit @ 1.5GHz, 4GB LPDDR4-3200 SDRAM.,
             # from:  Action detection of objects devices using deep learning in IoT applications,
             #  Rustemli, Sabir and Alani, Ahmed Yaseen Bishree and {\c{S}}ahin, G{\"o}khan and van Sark, Wilfried,
             # Analog Integrated Circuits and Signal Processing, 2025
            'id': 'RaspberryPi4b-4gb',
            'p_max': 6.4,
            'p_idle': 2.7,
            'cpus': 4,
        },
    }

    # using as ref PowerEdge R7715: https://www.spec.org/power_ssj2008/results/res2025q4/power_ssj2008-20250915-01539-power.html#1
    # 32 of 320 available from the benchmark, gives 10% usage at full capacity of the VM cpu.
    return profiles.get(profile_id)


def energy_from_cpu_estimation(device_profile, cpu_perc):
    """
    Based on:
        Hanafy, Walid A., Amr E. Mohamed, and Sameh A. Salem. "A new infrastructure elasticity control algorithm for containerized cloud." IEEE Access 7 (2019): 39731-39741.
    and:
        Li, Zhihua, et al. "Energy-Efficient and Load-Aware VM Placement in Cloud Data Centers: Energy-Efficient and Load-Aware VM Placement in Cloud Data Centers." Journal of Grid Computing 20.4 (2022): 39.


    A commonly used model is the one from Hanafy et al. and from Li et al.,  that calculates total server power (P_total) utilization
    over a given period:
    P_total = (P_max - P_idle) × CPU_utilization + P_idle
    Where:
    P_total is in W
    P_max = 239 W (full load)
    P_idle = 124 W (baseline)
    CPU_utilization = current CPU usage (0-100%)
    """
    p_max = device_profile['p_max']
    p_idle = device_profile['p_idle']

    # relative consumption from cpu usaged
    p_total = ((p_max - p_idle) * (cpu_perc)) / 100
    # basic usage from idle:
    p_total += p_idle

    return p_total


# def estimate_total_energy_consumption(energy_profile, schedule):
#     """
#     Eq. (4) from Li et al. (2022): EC = ∫ P(U(t)) dt

#     schedule: iterable of (cpu_perc, duration_hours)
#     """
#     total_wh = 0.0
#     for cpu_perc, duration_h in schedule:
#         p_total = energy_from_cpu_estimation(energy_profile, cpu_perc)
#         total_wh += p_total * duration_h
#     return total_wh  # Wh


def create_task_profiling_json(df, profiling_id, setup_devices, mock_edge=False, mock_edge_reporting=False):
    profiling_file_path = Path(POSTPROCESSING_TASK_PROFILES_DIR) / f'{profiling_id}.json'
    tasks_profile = create_tasks_energy_profile(df, setup_devices)

    with open(profiling_file_path, 'w') as f:
        json.dump(tasks_profile, f, indent=4)
    return profiling_file_path

def plot_use_case_processing_energy_by_step(results_by_setup, use_case, export=False):
    """
    Plot processing energy per step for one or more setups.
    Legend is placed below the x-axis labels.

    Parameters
    ----------
    results_by_setup : dict
        Mapping of setup name -> simulation output dict (with a "steps" key).
    use_case : str
        Use case title.
    export : bool, default False
        If True, omit the plot title (for use in the paper, where the
        LaTeX caption replaces it).

    Returns
    -------
    fig : matplotlib.figure.Figure
    ax : matplotlib.axes.Axes
    """
    records = []
    for setup_name, result in results_by_setup.items():
        for step_id, step in result["steps"].items():
            records.append({
                "setup": setup_name,
                "step_id": int(step_id),
                "step_name": step["step_name"],
                "energy_wh": step["energy"],
                "duration_h": step["duration"],  # step durations are in hours
            })

    df = pd.DataFrame(records).sort_values(["setup", "step_id"]).reset_index(drop=True)
    df["label"] = df["step_id"].astype(str) + ". " + df["step_name"]

    label_order = (
        df.drop_duplicates("step_id")
          .sort_values("step_id")["label"]
          .tolist()
    )
    df["label"] = pd.Categorical(df["label"], categories=label_order, ordered=True)

    # ---- Plot ----
    sns.set_theme(style="whitegrid", context="talk")
    fig, ax = plt.subplots(figsize=(12, 7))

    sns.lineplot(
        data=df,
        x="label",
        y="energy_wh",
        hue="setup",
        marker="o",
        linewidth=2.5,
        ax=ax,
    )

    for _, row in df.iterrows():
        ax.annotate(
            f"{row['energy_wh']:.2f}",
            xy=(row["label"], row["energy_wh"]),
            xytext=(0, 8),
            textcoords="offset points",
            ha="center",
            fontsize=FS_ANNOT,
        )

    if not export:
        ax.set_title(
            f"Processing Energy Consumption Throughout Use Case {use_case}",
            weight="bold", fontsize=FS_TITLE, pad=15,
        )
    ax.set_xlabel("")
    ax.set_ylabel("Processing Energy (Wh)", fontsize=FS_LABEL)
    ax.tick_params(axis="x", labelsize=FS_TICK, labelrotation=55)
    ax.tick_params(axis="y", labelsize=FS_TICK)
    plt.setp(ax.get_xticklabels(), ha="right")
    ax.set_ylim(0, df["energy_wh"].max() * 1.2)

    sns.despine()
    fig.tight_layout()

    # ---- Move legend below the x-axis labels ----
    sns.move_legend(
        ax,
        loc="center",
        # bbox_to_anchor=(0.5, -1.3),
        title="Deployment Setup",
        frameon=True,
        ncol=len(results_by_setup),
        fontsize=FS_LEGEND,
        title_fontsize=FS_LEGEND,
    )

    # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
    fname = os.path.join(
        POSTPROCESSING_IMGS_DIR,
        "use_case_energy_by_step.png",
    )
    fig.savefig(fname, bbox_inches="tight", dpi=300)

    return fig, ax


def plot_use_case_total_energy_by_setup(results_by_setup, use_case, export=False):
    """
    Bar plot of total energy consumption per deployment setup.

    Parameters
    ----------
    results_by_setup : dict
        Mapping of setup name -> simulation output dict (with a "totals" key).
    use_case : str
        Use case title.
    export : bool, default False
        If True, omit the plot title (for use in the paper, where the
        LaTeX caption replaces it).

    Returns
    -------
    fig : matplotlib.figure.Figure
    ax : matplotlib.axes.Axes
    """
    records = []
    for setup_name, result in results_by_setup.items():
        records.append({
            "setup": setup_name,
            "total_energy_kwh": result["totals"]["total_energy"] / 1000.0,
        })

    df = pd.DataFrame(records)

    # ---- Sort setups so color assignment is stable across runs ----
    sorted_setups = sorted(df["setup"].tolist())
    df = df.set_index("setup").loc[sorted_setups].reset_index()

    # ---- Plot ----
    sns.set_theme(style="whitegrid", context="talk")
    fig, ax = plt.subplots(figsize=(8, 6))

    sns.barplot(
        data=df,
        x="setup",
        y="total_energy_kwh",
        hue="setup",
        ax=ax,
        legend=False,
        order=sorted_setups,
    )

    # Annotate each bar with its value
    for container in ax.containers:
        ax.bar_label(container, fmt="%.2f", padding=3, fontsize=FS_ANNOT)

    if not export:
        ax.set_title(
            f"Total Energy Consumption per Deployment Setup - Use Case {use_case}",
            weight="bold", fontsize=FS_TITLE, pad=15,
        )
    ax.set_xlabel("Deployment Setup", fontsize=FS_LABEL)
    ax.set_ylabel("Total Energy (kWh)", fontsize=FS_LABEL)
    ax.tick_params(axis="both", labelsize=FS_TICK)
    ax.set_ylim(0, df["total_energy_kwh"].max() * 1.2)

    sns.despine()
    fig.tight_layout()

    # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
    fname = os.path.join(
        POSTPROCESSING_IMGS_DIR,
        "use_case_total_energy.png",
    )
    fig.savefig(fname, bbox_inches="tight", dpi=300)

    return fig, ax


def plot_use_case_total_proc_time_by_setup(results_by_setup, use_case, export=False):
    """
    Bar plot of total processing time per deployment setup.

    Parameters
    ----------
    results_by_setup : dict
        Mapping of setup name -> simulation output dict (with a "totals" key).
    use_case : str
        Use case title.
    export : bool, default False
        If True, omit the plot title (for use in the paper, where the
        LaTeX caption replaces it).

    Returns
    -------
    fig : matplotlib.figure.Figure
    ax : matplotlib.axes.Axes
    """
    records = []
    for setup_name, result in results_by_setup.items():
        records.append({
            "setup": setup_name,
            "proc_time": result["totals"]["proc_time"],
        })

    df = pd.DataFrame(records)

    # ---- Sort setups so color assignment is stable across runs ----
    sorted_setups = sorted(df["setup"].tolist())
    df = df.set_index("setup").loc[sorted_setups].reset_index()

    # ---- Plot ----
    sns.set_theme(style="whitegrid", context="talk")
    fig, ax = plt.subplots(figsize=(8, 6))

    sns.barplot(
        data=df,
        x="setup",
        y="proc_time",
        hue="setup",
        ax=ax,
        legend=False,
        order=sorted_setups,
    )

    # Annotate each bar with its value
    for container in ax.containers:
        ax.bar_label(container, fmt="%.2f", padding=3, fontsize=FS_ANNOT)

    if not export:
        ax.set_title(
            f"Total Processing Time per Deployment Setup - Use Case {use_case}",
            weight="bold", fontsize=FS_TITLE, pad=15,
        )
    ax.set_xlabel("Deployment Setup", fontsize=FS_LABEL)
    ax.set_ylabel("Total Processing Time (hours)", fontsize=FS_LABEL)
    ax.tick_params(axis="both", labelsize=FS_TICK)
    ax.set_ylim(0, df["proc_time"].max() * 1.2)

    sns.despine()
    fig.tight_layout()

    # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
    fname = os.path.join(
        POSTPROCESSING_IMGS_DIR,
        "use_case_proc_time.png",
    )
    fig.savefig(fname, bbox_inches="tight", dpi=300)

    return fig, ax


def _unify_violin_lines(parts, color='C0', lw=1.0):
    """Force all internal violin traces to one colour, overriding the cycle."""
    for key in ('cmeans', 'cmedians', 'cbars', 'cmins', 'cmaxes'):
        art = parts.get(key)
        if art is not None:
            art.set_color(color)
            art.set_linewidth(lw)

def plot_resource_dist_combined(df, setup, y_limit=False, export=False):
    """
    Violin distribution of BOTH total CPU and total MEM (Service + DB)
    per service, overlaid on the same plot.

    Encoding:
        - Colour  = service identity (Set3, matches plot_p99_rtt_distribution_violin)
        - Pattern = resource: CPU = solid, MEM = hatched ('///')
        - Internal violin traces (mean/median/extrema/bars) are pinned to the
          same colour on both resources so the only difference is the fill.

    Font sizes are tuned for paper publication (larger labels/ticks/legend).

    Each workload's figure is saved as
        POSTPROCESSING_IMGS_DIR/cpu_mem_dist_{setup}_{workload}.png
    """
    df = df[df['setup'] == setup].copy()
    if df.empty or 'T_CPU' not in df.columns or 'T_MEM' not in df.columns:
        return


    all_services = sorted(df['service'].unique())
    n_all = len(all_services)
    service_colors = {
        svc: plt.cm.Set3(i / max(n_all, 1))
        for i, svc in enumerate(all_services)
    }

    # Colour used for all internal traces — matches matplotlib's default C0,
    # i.e. what CPU violins used to show before the cycle shifted for MEM.
    TRACE_COLOR = 'C0'

    for workload in ['low', 'medium', 'high']:
        df_wl = df[df['workload'] == workload]
        if df_wl.empty:
            continue

        positions        = []
        tick_labels      = []
        cpu_data, cpu_positions, cpu_services = [], [], []
        mem_data, mem_positions, mem_services = [], [], []

        for i, service in enumerate(all_services):
            svc_df = df_wl[df_wl['service'] == service]
            cpu_vals = svc_df['T_CPU'].dropna().values
            mem_vals = svc_df['T_MEM'].dropna().values
            if len(cpu_vals) == 0 and len(mem_vals) == 0:
                continue
            positions.append(i)
            tick_labels.append(service)
            if len(cpu_vals):
                cpu_data.append(cpu_vals)
                cpu_positions.append(i - 0.18)
                cpu_services.append(service)
            if len(mem_vals):
                mem_data.append(mem_vals)
                mem_positions.append(i + 0.18)
                mem_services.append(service)

        if not positions:
            continue

        fig, ax = plt.subplots(figsize=(12, 7))

        # ---------- CPU violins — solid ----------
        if cpu_data:
            parts_cpu = ax.violinplot(
                cpu_data, positions=cpu_positions,
                showmeans=True, showmedians=True, showextrema=True,
                widths=0.32,
            )
            for i, pc in enumerate(parts_cpu['bodies']):
                pc.set_facecolor(service_colors[cpu_services[i]])
                pc.set_alpha(0.75)
                pc.set_edgecolor('black')
                pc.set_linewidth(0.5)
            _unify_violin_lines(parts_cpu, color=TRACE_COLOR)

        # ---------- MEM violins — striped ----------
        if mem_data:
            parts_mem = ax.violinplot(
                mem_data, positions=mem_positions,
                showmeans=True, showmedians=True, showextrema=True,
                widths=0.32,
            )
            for i, pc in enumerate(parts_mem['bodies']):
                pc.set_facecolor(service_colors[mem_services[i]])
                pc.set_alpha(0.75)
                pc.set_edgecolor('black')
                pc.set_linewidth(0.5)
                pc.set_hatch('///')
            _unify_violin_lines(parts_mem, color=TRACE_COLOR)

        # ---------- Mean annotations ----------
        for pos, data in zip(cpu_positions, cpu_data):
            m = float(np.mean(data))
            ax.text(pos, m, f'{m:.1f}', ha='center', va='bottom',
                    fontsize=FS_ANNOT, color='darkblue', fontweight='bold')
        for pos, data in zip(mem_positions, mem_data):
            m = float(np.mean(data))
            ax.text(pos, m, f'{m:.1f}', ha='center', va='bottom',
                    fontsize=FS_ANNOT, color='darkblue', fontweight='bold')

        # ---------- Axes ----------
        ax.set_xticks(positions)
        ax.set_xticklabels(tick_labels, rotation=45, ha='right',
                           fontsize=FS_TICK)
        ax.set_ylabel('Resource usage % (Service + DB)',
                      fontsize=FS_LABEL)
        ax.tick_params(axis='y', labelsize=FS_TICK)
        if not y_limit:
            y_limit = 100
        ax.set_ylim(0, y_limit)
        if not export:
            ax.set_title(
                f'{setup.capitalize()}: Total CPU & MEM Distribution by Service – '
                f'Workload: {workload.capitalize()}',
                weight='bold', fontsize=FS_TITLE,
            )
        ax.grid(axis='y', alpha=0.3, linestyle='--')

        # ---------- Resource legend only ----------
        resource_handles = [
            Patch(facecolor='lightgray', edgecolor='black', label='CPU (solid)'),
            Patch(facecolor='lightgray', edgecolor='black', hatch='///',
                  label='MEM (striped)'),
        ]
        ax.legend(
            handles=resource_handles, title='Resource',
            loc='upper right', frameon=True,
            fontsize=FS_LEGEND, title_fontsize=FS_LEGEND,
        )

        plt.tight_layout()

        # ---------- Save to POSTPROCESSING_IMGS_DIR ----------
        setup_token = (str(setup).lower()
                       .replace(' ', '_')
                       .replace('/', '_')
                       .replace('\\', '_'))
        fname = os.path.join(
            POSTPROCESSING_IMGS_DIR,
            f"cpu_mem_dist_{setup_token}_{workload}.png",
        )
        fig.savefig(fname, bbox_inches='tight', dpi=300)

        plt.show()
