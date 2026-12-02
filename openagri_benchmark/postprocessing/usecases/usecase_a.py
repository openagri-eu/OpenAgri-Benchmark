import datetime

from .base import BaseUseCase


class UseCaseA(BaseUseCase):
    """
    Use Case A: Integrated crop-protection and pesticide use reporting for vineyards
    (Farm Calendar, Pest and Disease Management, Weather Service, and Reporting)

    A micro SME with expertise in ICT is located in a rural area in Greece and wants to get into
    the smart agriculture business. They decided to collaborate with local farm advisors and to
    offer digital services including recording of farm management practices, decision support on
    crop protection and reporting about pesticides use. They have a new contract with a farmers
    association (cooperative) cultivating vineyards.

    The size of the association depends on the workload level (see the workload table): each
    cooperative member is one farm, managing **5 parcels** of 1-5 hectares each, given the high
    land fragmentation reported for Greek farms. Each farm has about three active user accounts:
    an owner, a manager, and an external advisor.

    | Workload | Active users | Farms (cooperative members) | Parcels (farms x 5) | Requests/s |
    |----------|-------------:|----------------------------:|--------------------:|-----------:|
    | Low      |          100 |                          33 |                 165 |          1 |
    | Medium   |        1,500 |                         500 |               2,500 |         30 |
    | High     |        3,000 |                       1,000 |               5,000 |         60 |

    For simplicity, the Low workload is executed at 1 request/s instead of 2, since both rates are
    very small and produce the same load profile. In Greece, most cooperatives have between 100 and
    1,000 members (Amat et al., 2019), so a base of Medium workload is a good representative of the
    Greek context.

    For grapevines, the "cultivation period" usually means the period from budbreak to harvest.
    In most wine-grape and table-grape regions, it lasts about 150-200 days. In Mediterranean
    climates, grapevines often start active growth around March-April and are harvested around
    September-October, depending on variety, altitude, irrigation, and intended use.

    The initial date of the simulation is set for the last day of February (one day to set up all
    the services and register parcels, etc.) and the final date is set for the first day of
    November, after the harvest and reporting.

    Task workload levels: each task first defines the total number of operations needed in the
    use case (e.g., farms x assets per farm, or parcels x days x times per day). This total is then
    divided by the requests per second of the task's workload level, which gives the number of
    repetitions. Lowering a task's workload therefore does not change its total number of
    operations, only how many of them are sent concurrently.

    * Base workload: kept for tasks where many users are likely to send requests at the same
      time. These are daily activities (weather forecasts, growing-degree-day and pest/disease
      risk queries, and calendar navigation), activities that may be triggered at the same time
      by weather or risk alerts (plant protection applications), intensive monitoring operations
      (flowering, veraison, and ripeness sampling rounds), and deadline-driven tasks (end-of-season
      practice and pesticide-use reports).
    * Reduced workload (one level lower than the base workload, but never below Low): used for
      tasks that happen at a low frequency and are spread over the period, so it is unlikely that
      many users perform them in the exact same second. These are the setup registrations (farms,
      parcels, and assets) and the occasional field records (observations and realised activities
      registered once or a few times per parcel in a period, or only twice in a day).
    """

    def __init__(self, base_workload, deployment_setup, tasks_profiling_id):
        init = datetime.date(2026, 2, 28)  # setup only, one day before March–April starts
        end = datetime.date(2026, 11, 1)   # after September–October (harvest + reporting)
        super().__init__(base_workload, deployment_setup, init, end, tasks_profiling_id)
        self.steps = {
            1: {
                'name': '1Day-Feb',
                'func': self.farm_parcel_and_crop_creation_step,
            },
            2: {
                'name': 'March',
                'func': self.march_budbreak_weed_first_disease_monitoring_step,
            },
            3: {
                'name': 'April',
                'func': self.april_shoot_thinning_sucker_removal_canopy_management_step,
            },
            4: {
                'name': 'May',
                'func': self.may_shoot_positioning_flowering_disease_protection_step,
            },
            5: {
                'name': 'June',
                'func': self.june_fruit_set_leaf_removal_cluster_thinning_irrigation_step,
            },
            6: {
                'name': 'July',
                'func': self.july_canopy_trimming_veraison_pest_disease_step,
            },
            7: {
                'name': 'August',
                'func': self.august_ripeness_final_irrigation_harvest_planning_step,
            },
            8: {
                'name': 'Sept-Oct',
                'func': self.september_october_harvest_and_reporting_step,
            },
        }

    def daily_navigation_tasks(self, days):
        task_scheduling = []

        # Farmer selects a parcel before viewing anything
        task_workload = self.workload
        times_per_day = 4
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'filter_parcels', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (times_per_day, 'times/day')],
            description='Farmer selects a parcel from their list to view its details.',
        ))

        # Then views the monthly activities list for that parcel
        # (e.g. reopening the view, or navigating to other months)
        task_workload = self.lower_workload
        times_per_day = 2
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'monthly_activities', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (times_per_day, 'times/day')],
            description='Farmer opens the monthly calendar view for a parcel.',
        ))

        # Then views into specific activity details
        # (a couple of activity details per parcel per day)
        task_workload = self.workload
        times_per_day = 4
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'get_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (times_per_day, 'times/day')],
            description='Farmer opens detail view of a specific calendar activity.',
        ))

        return task_scheduling

    def farm_parcel_and_crop_creation_step(self):
        days = 1
        task_scheduling = []

        # One farm per cooperative member
        task_workload = self.lower_workload
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_farm', task_workload,
            factors=[(self.farms, 'farms')],
            description='Register one farm per cooperative member.',
        ))

        # Parcels across all farms
        task_workload = self.lower_workload
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_parcel', task_workload,
            factors=[(self.farms, 'farms'), (self.parcels_per_farm, 'parcels/farm')],
            description=f'Register {self.parcels_per_farm} parcels per farm.',
        ))

        # Grapevine crop assets
        task_workload = self.lower_workload
        crops_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_crop', task_workload,
            factors=[(self.parcels, 'parcels'), (crops_per_parcel, 'crop/parcel')],
            description='Register grapevine crops for each parcel.',
        ))

        # Machinery assets (same base task as crop assets)
        task_workload = self.lower_workload
        machinery_per_farm = 5
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_crop', task_workload,
            factors=[(self.farms, 'farms'), (machinery_per_farm, 'machinery assets/farm')],
            description='Register some machinery assets for each farm (same base task as crop assets).',
        ))

        # Fertilizer and pesticide assets (same base task as crop assets)
        task_workload = self.lower_workload
        agrochemicals_per_farm = 5
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_crop', task_workload,
            factors=[(self.farms, 'farms'), (agrochemicals_per_farm, 'fertilizer/pesticide assets/farm')],
            description='Register some fertilizers and pesticides assets for each farm (same base as crop assets).',
        ))

        # New activity/observation types for this use case
        # (shared across the whole instance, so created once per type, not per farm).
        # Low workload: this is a one-off setup done sequentially by a single admin, not
        # concurrently by many users; a higher workload would create far more types than needed.
        task_workload = 'low'
        new_activity_types = [
            'weed control',
            'leaf removal',
            'cluster thinning',
            'canopy trimming',
            'harvest planning',
            'harvest',
        ]
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_activity_type', task_workload,
            factors=[(len(new_activity_types), f'activity types ({", ".join(new_activity_types)})')],
            description='Creating new generic activity types specific for the use case (shared by all farms).',
        ))

        # task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def march_budbreak_weed_first_disease_monitoring_step(self):
        # March period length (31 days)
        days = 31

        task_scheduling = []

        # Daily weather forecast per parcel
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel for budbreak and disease-risk context.',
        ))

        # Daily GDD calculation per parcel
        task_workload = self.workload
        gdd_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_gdd', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (gdd_per_day, 'calculation/day')],
            description='Daily growing-degree-day calculation per parcel to track budbreak progression.',
        ))

        # Daily pest/disease risk per parcel
        task_workload = self.workload
        risk_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_risk', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (risk_per_day, 'query/day')],
            description='Daily pest/disease infestation risk query per parcel for first disease monitoring.',
        ))

        # Budbreak observation, once per parcel
        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record budbreak monitoring observation on each parcel.',
        ))

        # Weed control activity, once per parcel
        task_workload = self.lower_workload
        activities_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'activity/parcel')],
            description='Record realised weed control activity on each parcel.',
        ))

        # First disease monitoring observation, once per parcel
        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record first disease monitoring observation on each parcel.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def april_shoot_thinning_sucker_removal_canopy_management_step(self):
        # Phenology/shoot observations during active growth, roughly weekly per parcel
        obs_rounds = 4  # ~one monitoring round per week over April

        # April period length (30 days)
        days = 30

        task_scheduling = []

        # Daily weather forecast per parcel
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel to guide canopy management timing.',
        ))

        # Daily GDD calculation per parcel
        task_workload = self.workload
        gdd_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_gdd', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (gdd_per_day, 'calculation/day')],
            description='Daily growing-degree-day calculation per parcel to track vine development.',
        ))

        # Daily pest/disease risk per parcel
        task_workload = self.workload
        risk_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_risk', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (risk_per_day, 'query/day')],
            description='Daily pest/disease infestation risk query per parcel during early canopy growth.',
        ))

        # Shoot development / phenology observations, roughly weekly
        task_workload = self.lower_workload
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_rounds, 'monitoring rounds')],
            description='Record shoot development / phenology stage observation on each parcel during active growth.',
        ))

        # Early canopy assessment, once per parcel
        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record early canopy assessment observation on each parcel (density, vigor, light penetration).',
        ))

        # Early disease/pest symptoms noticed during canopy work, once per parcel
        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record any early disease/pest symptoms noticed during manual canopy work on each parcel.',
        ))

        # Shoot thinning: once per parcel per season
        task_workload = self.lower_workload
        activities_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'shoot thinning/parcel')],
            description='Record realised shoot thinning activity on each parcel.',
        ))

        # Sucker removal: typically repeated once
        task_workload = self.lower_workload
        activities_per_parcel = 2
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'sucker removals/parcel')],
            description='Record realised sucker removal activity on each parcel.',
        ))

        # Canopy management: several small interventions per parcel
        task_workload = self.lower_workload
        activities_per_parcel = 3
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'canopy interventions/parcel')],
            description='Record realised early canopy management activity on each parcel.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def may_shoot_positioning_flowering_disease_protection_step(self):
        # May period length (31 days)
        days = 31

        # Flowering monitoring is intensive; roughly every 2–3 days per parcel over May
        flowering_obs_rounds = 12

        task_scheduling = []

        # --- Daily automated context ---
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel for flowering and disease-protection timing.',
        ))

        task_workload = self.workload
        gdd_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_gdd', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (gdd_per_day, 'calculation/day')],
            description='Daily growing-degree-day calculation per parcel to track flowering progression.',
        ))

        task_workload = self.workload
        risk_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_risk', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (risk_per_day, 'query/day')],
            description='Daily pest/disease infestation risk query per parcel during flowering.',
        ))

        # --- Realised farming activities ---
        task_workload = self.lower_workload
        activities_per_parcel = 2
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'shoot positionings/parcel')],
            description='Record realised shoot positioning activity on each parcel.',
        ))

        task_workload = self.workload
        activities_per_parcel = 3
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'disease-protection applications/parcel')],
            description='Record realised disease-protection (plant protection product) applications on each parcel.',
        ))

        # --- Observations ---
        task_workload = self.workload
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (flowering_obs_rounds, 'flowering monitoring rounds')],
            description='Record flowering monitoring observation on each parcel (stage, uniformity, bloom).',
        ))

        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record disease/pest symptoms noticed during shoot positioning and disease-protection rounds.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def june_fruit_set_leaf_removal_cluster_thinning_irrigation_step(self):
        # June period length (30 days)
        days = 30

        task_scheduling = []

        # --- Daily automated context ---
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel for irrigation and canopy-management decisions.',
        ))

        task_workload = self.workload
        gdd_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_gdd', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (gdd_per_day, 'calculation/day')],
            description='Daily growing-degree-day calculation per parcel to track fruit development.',
        ))

        task_workload = self.workload
        risk_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_risk', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (risk_per_day, 'query/day')],
            description='Daily pest/disease infestation risk query per parcel during fruit set and cluster development.',
        ))

        # --- Realised farming activities ---
        task_workload = self.lower_workload
        activities_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'leaf removal/parcel')],
            description='Record realised leaf removal activity on each parcel.',
        ))

        task_workload = self.lower_workload
        activities_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'cluster thinning/parcel')],
            description='Record realised cluster thinning activity on each parcel.',
        ))

        # Irrigation: roughly weekly over June
        task_workload = self.lower_workload
        activities_per_parcel = 4
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'irrigation activities/parcel')],
            description='Record realised irrigation management activity on each parcel (repeated through the period).',
        ))

        # --- Observations ---
        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record fruit set assessment observation on each parcel.',
        ))

        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record any disease/pest symptoms noticed during fruit set and cluster work on each parcel.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def july_canopy_trimming_veraison_pest_disease_step(self):
        # July period length (31 days)
        days = 31

        # Veraison monitoring is intensive during the ripening transition
        veraison_obs_rounds = 15

        task_scheduling = []

        # --- Daily automated context ---
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel for canopy trimming and pest/disease control timing.',
        ))

        task_workload = self.workload
        gdd_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_gdd', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (gdd_per_day, 'calculation/day')],
            description='Daily growing-degree-day calculation per parcel to track veraison progression.',
        ))

        task_workload = self.workload
        risk_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_risk', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (risk_per_day, 'query/day')],
            description='Daily pest/disease infestation risk query per parcel during veraison.',
        ))

        # --- Realised farming activities ---
        task_workload = self.lower_workload
        activities_per_parcel = 2
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'canopy trimmings/parcel')],
            description='Record realised canopy trimming activity on each parcel.',
        ))

        task_workload = self.workload
        activities_per_parcel = 3
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'pest/disease control applications/parcel')],
            description='Record realised pest and disease control (plant protection product) applications on each parcel.',
        ))

        # --- Observations ---
        task_workload = self.workload
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (veraison_obs_rounds, 'veraison monitoring rounds')],
            description='Record veraison monitoring observation on each parcel (colour change, ripening stage).',
        ))

        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record pest/disease symptoms noticed during canopy trimming and control rounds on each parcel.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def august_ripeness_final_irrigation_harvest_planning_step(self):
        # August period length (31 days)
        days = 31

        # Ripeness sampling intensifies approaching harvest
        ripeness_obs_rounds = 20

        task_scheduling = []

        # --- Daily automated context ---
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel for final irrigation and harvest-planning decisions.',
        ))

        task_workload = self.workload
        gdd_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_gdd', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (gdd_per_day, 'calculation/day')],
            description='Daily growing-degree-day calculation per parcel to track ripening progression.',
        ))

        task_workload = self.workload
        risk_per_day = 1
        task_scheduling.append(self._schedule_task(
            'pestanddisease', 'calculate_risk', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (risk_per_day, 'query/day')],
            description='Daily pest/disease infestation risk query per parcel approaching harvest.',
        ))

        # --- Realised farming activities ---
        task_workload = self.lower_workload
        activities_per_parcel = 2
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'final irrigation decisions/parcel')],
            description='Record realised final irrigation decision activity on each parcel.',
        ))

        task_workload = self.lower_workload
        activities_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'harvest planning/parcel')],
            description='Record realised harvest planning activity on each parcel.',
        ))

        # --- Observations ---
        task_workload = self.workload
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (ripeness_obs_rounds, 'ripeness sampling rounds')],
            description='Record ripeness sampling observation on each parcel (sugar, acidity, phenolics).',
        ))

        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record final disease/pest symptoms check on each parcel before harvest.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling

    def september_october_harvest_and_reporting_step(self):
        # September–October period length (30 + 31 days), up to the end of the simulation (1 November)
        days = 30 + 31

        task_scheduling = []

        # --- Daily automated context (still used for harvest-timing decisions) ---
        task_workload = self.workload
        forecasts_per_day = 1
        task_scheduling.append(self._schedule_task(
            'weather', 'get_daily_forecast', task_workload,
            factors=[(self.parcels, 'parcels'), (days, 'days'), (forecasts_per_day, 'forecast/day')],
            description='Daily weather forecast per parcel to finalise harvest timing.',
        ))

        # --- Realised farming activities ---
        task_workload = self.lower_workload
        activities_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_gen_activity', task_workload,
            factors=[(self.parcels, 'parcels'), (activities_per_parcel, 'harvest/parcel')],
            description='Record realised harvest activity on each parcel.',
        ))

        # --- Observations ---
        task_workload = self.lower_workload
        obs_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'farmcalendar', 'register_obs', task_workload,
            factors=[(self.parcels, 'parcels'), (obs_per_parcel, 'observation/parcel')],
            description='Record final pre-harvest observation (ripeness confirmation, yield estimate) on each parcel.',
        ))

        # --- Reporting ---
        task_workload = self.workload
        reports_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'reporting', 'standalone_report', task_workload,
            factors=[(self.parcels, 'parcels'), (reports_per_parcel, 'report/parcel')],
            description='Generate per-parcel report of all farm practices applied over the cultivation period.',
        ))

        task_workload = self.workload
        reports_per_parcel = 1
        task_scheduling.append(self._schedule_task(
            'reporting', 'pesticides_report', task_workload,
            factors=[(self.parcels, 'parcels'), (reports_per_parcel, 'report/parcel')],
            description='Generate per-parcel annual pesticide-use report.',
        ))

        task_scheduling.extend(self.daily_navigation_tasks(days))
        return task_scheduling
