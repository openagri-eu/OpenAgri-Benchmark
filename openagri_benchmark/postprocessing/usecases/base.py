import math
import inspect
import json
import os

from openagri_benchmark.conf import (
    POSTPROCESSING_TASK_PROFILES_DIR,
    POSTPROCESSING_USECASES_RESULTS_DIR
)



class BaseUseCase(object):

    def __init__(self, base_workload, deployment_setup, init_datetime, end_datatime, tasks_profiling_id):
        self.workload = base_workload
        self.workload_details = {
            'low':    {'users': 100,   'farms': 33,    'rps': 1}, #1-2 rps are basically the same in this case, so using 1 for simplicity in dealing with repetitions
            'medium': {'users': 1500, 'farms': 500,   'rps': 30},
            'high':   {'users': 3000, 'farms': 1000, 'rps': 60},
        }
        self.lower_workload = {'low': 'low', 'medium': 'low', 'high': 'medium'}[self.workload]
        self.farms = self.workload_details[self.workload]['farms']
        self.parcels_per_farm = 5
        self.parcels = self.farms * self.parcels_per_farm

        self.deployment_setup = deployment_setup
        self.init_datetime = init_datetime
        self.current_datetime = init_datetime
        self.end_datetime = end_datatime
        self.total_hours = (self.end_datetime - self.init_datetime).total_seconds() / 3600
        self.tasks_profiling = self.load_task_profile(tasks_profiling_id)
        self.steps = {
        }


    def _schedule_task(self, service, task, workload, factors, description):
        """Build one task-scheduling entry.

        workload:    workload profile for this task ('low', 'medium', 'high').
        factors:     list of (count, label) pairs; their product is the total number
                     of operations needed, e.g. [(self.parcels, 'parcels'), (days, 'days')].
        description: what the task simulates.

        repetition = total operations / workload rps, rounded up.
        """
        workload_rps = self.workload_details[workload]['rps']
        total = math.prod(count for count, _ in factors)
        repetition = math.ceil(total / workload_rps)
        breakdown = ' x '.join(f'{count} {label}' for count, label in factors)
        return {
            'service': service,
            'task': task,
            'workload': workload,
            'repetition': repetition,
            'total': total,
            'repetition_detail': f'{breakdown} = {total} / {workload_rps} rps ({workload} workload) = {repetition} repetitions',
            'description': description,


        }
    def load_task_profile(self, tasks_profiling_id):
        profiling_file_path = os.path.join(POSTPROCESSING_TASK_PROFILES_DIR, f'{tasks_profiling_id}.json')
        with open(profiling_file_path, 'r') as f:
            return json.load(f)

    def get_stats_for_task_scheduling(self, task_scheduling):
        total_energy = 0
        deployment_profiling = self.tasks_profiling[self.deployment_setup]['tasks']
        total_duration = 0
        for task_s in task_scheduling:
            task_workloads = deployment_profiling[task_s['workload']]
            tasks_service = task_workloads[task_s['service']]

            task_profile = tasks_service[task_s['task']]
            task_energy_w = task_profile['energy']
            task_duration = task_profile['rtt'] * task_s['repetition']
            task_duration_h = task_duration / 360
            task_energy_wh = task_energy_w * task_duration_h
            total_energy += task_energy_wh
            total_duration += task_duration_h
        return {
            'energy': total_energy,
            'duration': total_duration,
            'scheduling': task_scheduling,
        }

    def calculate_iddle(self, proc_time):
        iddle_time_h = self.total_hours - proc_time
        iddle_energy = self.tasks_profiling[self.deployment_setup]['meta']['iddle_energy']
        iddle_total_energy = iddle_energy * iddle_time_h
        return {
            'iddle_energy': iddle_total_energy,
            'iddle_time': iddle_time_h,
        }


    def run(self):
        totals = {
            'proc_energy': 0,
            'proc_time': 0
        }
        steps_results = {}
        for step, step_details in self.steps.items():
            step_name = step_details['name']
            task_stats = {'step_name': step_name}

            task_scheduling_op = step_details['func']
            task_scheduling = task_scheduling_op()
            task_stats.update(self.get_stats_for_task_scheduling(task_scheduling))
            steps_results[step] = task_stats
            totals['proc_energy'] += task_stats['energy']
            totals['proc_time'] += task_stats['duration']
            # print(f"{step_name} has {task_stats['duration']} ({task_stats['duration']/24} days of total proc time)")

        totals.update(self.calculate_iddle(totals['proc_time']))
        totals['total_energy'] = totals['proc_energy'] + totals['iddle_energy']
        totals['total_time'] = totals['proc_time'] + totals['iddle_time']
        results = {
            'steps': steps_results,
            'totals': totals,
            'usecase_setup': {
                'workload': self.workload,
                'users': self.workload_details[self.workload]['users'],
                'rps': self.workload_details[self.workload]['rps'],
                'farms': self.farms,
                'parcels_per_farm': self.parcels_per_farm,
                'parcels': self.parcels,
            }
        }
        self.save_results(results)
        return results

    def save_results(self, results):
        file_name = f'{self.__class__.__name__}_{self.deployment_setup}_{self.workload}.json'
        file_path = os.path.join(POSTPROCESSING_USECASES_RESULTS_DIR, file_name)
        with open(file_path, 'w') as f:
            json.dump(results, f, indent=4)


    @classmethod
    def get_markdown_of_usecase_steps(cls, results):
        # ---- Header: class name + class docstring ----
        title = f'# {cls.__name__}\n'
        desc = (inspect.getdoc(cls) or '').strip()
        full_md_text = title + '\n' + desc + '\n\n' if desc else title + '\n'

        # ---- Simulation setup: base workload and use-case size ----
        setup = results.get('usecase_setup')
        if setup:
            full_md_text += "## Simulation setup\n\n"
            full_md_text += f"* *Base workload* : {setup['workload'].capitalize()} ({setup['rps']} RPS, about {setup['users']} active users)\n"
            full_md_text += f"* *Total farms (cooperative members)* : {setup['farms']}\n"
            full_md_text += f"* *Total parcels* : {setup['parcels']} ({setup['parcels_per_farm']} parcels per farm)\n\n"

        full_md_text += "Table with detailed tasks per step/period: \n"
        full_md_text += "* *Service* : Which service is responsible for handling this task.\n"
        full_md_text += "* *Task* : Relates to specific a endpoint in a service web API.\n"
        full_md_text += "* *Workload* : Real-world workload profile use to simulated this task. Low = 1 Request Per Seconds(RPS); Medium = 30 RPS; High = 60 RPS\n"
        full_md_text += "* *Total* : Total number of times this task is repeated (base repetition and workload RPS are taken into account).\n"
        full_md_text += "* *Rep. Details* : How the base repetitions were calculated: the total number of operations needed in the use case, divided by the workload RPS (rounded up).\n"
        full_md_text += "* *Description* : Description of the task being simulated.\n"
        for step_i, step_dict in results['steps'].items():
            title = f'## {step_i}: {step_dict["step_name"]}\n'

            headers = ["Service", "Task", "Description", "Workload", "Total","Base Rep.", "Rep. Details", ]

            md_table = '\n'
            md_table += ("| " + " | ".join(headers) + " |" + "\n")
            md_table += ("|" + "|".join(["---"] * len(headers)) + "|" + "\n")

            for entry in step_dict["scheduling"]:
                row = [
                    entry["service"],
                    entry["task"],
                    entry["description"],
                    entry["workload"],
                    str(entry.get("total")),
                    str(entry.get("repetition")),
                    entry.get("repetition_detail", ""),
                ]
                md_table += ("| " + " | ".join(row) + " |" + '\n')

            step_text = title + md_table + "\n"
            full_md_text += step_text
        return full_md_text

    @classmethod
    def get_latex_of_usecase_steps(cls, results):
        latex = ''

        # ---- Simulation setup: base workload and use-case size ----
        setup = results.get('usecase_setup')
        if setup:
            latex += "Simulation setup:\n"
            latex += "\\begin{itemize}\n"
            latex += f"    \\item \\emph{{Base workload}}: {setup['workload'].capitalize()} ({setup['rps']}~RPS, about {setup['users']:,} active users)\n"
            latex += f"    \\item \\emph{{Total farms (cooperative members)}}: {setup['farms']:,}\n"
            latex += f"    \\item \\emph{{Total parcels}}: {setup['parcels']:,} ({setup['parcels_per_farm']} parcels per farm)\n"
            latex += "\\end{itemize}\n\n"

        # ---- Column legend ----
        latex += "The tables below list the tasks scheduled in each step of the use case:\n"
        latex += "\\begin{itemize}\n"
        latex += "    \\item \\emph{Service}: service responsible for handling the task.\n"
        latex += "    \\item \\emph{Task}: specific endpoint of the service web API.\n"
        latex += "    \\item \\emph{Description}: agricultural activity being simulated.\n"
        latex += "    \\item \\emph{Workload}: workload level used to simulate the task (Low = 1~RPS; Medium = 30~RPS; High = 60~RPS).\n"
        latex += "    \\item \\emph{Total}: total number of operations of the task needed in the use case.\n"
        latex += "    \\item \\emph{Rep. Details}: how the total and the base repetitions were calculated.\n"
        latex += "\\end{itemize}\n\n"

        # ---- One table per step ----
        headers = ["Service", "Task", "Description", "Workload", "Total", "Rep. Details"]
        for step_i, step_dict in results['steps'].items():
            latex += "\\begin{table*}[htbp]\n"
            latex += "\\centering\n"
            latex += f"\\caption{{Scheduled tasks of step {step_i} ({step_dict['step_name']}).}}\n"
            latex += f"\\label{{apdx:tab:usecase-step-{step_i}}}\n"
            latex += "\\scriptsize\n"
            latex += "\\begin{tabularx}{\\linewidth}{@{}llXlrX@{}}\n"
            latex += "\\toprule\n"
            latex += " & ".join(f"\\textbf{{{h}}}" for h in headers) + " \\\\\n"
            latex += "\\midrule\n"

            for entry in step_dict["scheduling"]:
                row = [
                    entry["service"],
                    entry["task"].replace('_', '\\_'),
                    entry["description"],
                    entry["workload"].capitalize(),
                    f"{entry['total']:,}",
                    entry.get("repetition_detail", "").replace(' x ', ' $\\times$ '),
                ]
                latex += " & ".join(row) + " \\\\\n"

            latex += "\\bottomrule\n"
            latex += "\\end{tabularx}\n"
            latex += "\\end{table*}\n\n"

        return latex
