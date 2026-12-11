//! The world simulation core: engine state, fixed-step tick loop, stage
//! flow, and score persistence. No TUI imports here.
//!
//! The heavier subsystems live in sibling child modules so each file stays
//! focused: [`player`], [`enemies`], [`combat`], and [`powerups`]. Child
//! modules share the private [`Engine`] fields by design.

mod combat;
mod enemies;
mod player;
mod powerups;

use std::fs;
use std::path::{Path, PathBuf};

use crate::game::entities::{Bullet, Effect, Enemy, EnemyKind, Player, PowerUp};
use crate::game::map::{stage_map, GameMap, Tile};
use crate::game::rng::Rng;
use crate::game::types::{Dir, GameState, InputState, Pos};

/// Fixed simulation step (~30 Hz). The UI runs faster; physics never does.
pub const TICK_MS: u64 = 33;
/// Number of stages in the campaign.
pub const TOTAL_STAGES: u32 = 5;

/// Deterministic enemy roster per stage (12-16 enemies).
pub fn wave_composition(stage: u32) -> Vec<EnemyKind> {
    let (basic, fast, power, armored) = match stage {
        1 => (8, 4, 0, 0),
        2 => (6, 4, 4, 0),
        3 => (4, 4, 4, 2),
        4 => (4, 4, 4, 4),
        _ => (2, 4, 5, 5),
    };
    let mut v = Vec::with_capacity(basic + fast + power + armored);
    for kind in [
        EnemyKind::Basic,
        EnemyKind::Fast,
        EnemyKind::Power,
        EnemyKind::Armored,
    ] {
        let n = match kind {
            EnemyKind::Basic => basic,
            EnemyKind::Fast => fast,
            EnemyKind::Power => power,
            EnemyKind::Armored => armored,
        };
        for _ in 0..n {
            v.push(kind);
        }
    }
    v
}

/// Parse a stored high score; tolerant of missing/garbage files.
pub fn parse_high_score(raw: &str) -> u32 {
    const KEY: &str = "high_score";
    let Some(idx) = raw.find(KEY) else {
        return 0;
    };
    let rest = &raw[idx + KEY.len()..];
    let digits: String = rest
        .chars()
        .skip_while(|c| !c.is_ascii_digit())
        .take_while(|c| c.is_ascii_digit())
        .collect();
    digits.parse().unwrap_or(0)
}

pub fn load_high_score(path: &Path) -> u32 {
    fs::read_to_string(path)
        .map(|s| parse_high_score(&s))
        .unwrap_or(0)
}

pub fn save_high_score(path: &Path, score: u32) {
    let body = format!("{{\n  \"high_score\": {score}\n}}\n");
    let _ = fs::write(path, body);
}

/// Parse a built-in stage map; built-ins are covered by tests, but fall back
/// to a minimal valid field so the runtime never panics.
fn builtin_map(stage: u32) -> GameMap {
    let src = stage_map(stage).unwrap_or("");
    GameMap::from_ascii(src).unwrap_or_else(|_| GameMap::minimal())
}

/// The full game world.
pub struct Engine {
    pub state: GameState,
    /// Current stage, 1-based.
    pub stage: u32,
    /// Stage selected on the title screen, 1..=TOTAL_STAGES.
    pub selected_stage: u32,
    pub map: GameMap,
    pub player: Option<Player>,
    pub enemies: Vec<Enemy>,
    pub bullets: Vec<Bullet>,
    pub powerups: Vec<PowerUp>,
    pub effects: Vec<Effect>,
    pub score: u32,
    pub lives: u32,
    pub high_score: u32,
    pub rng: Rng,
    pub tick_count: u64,
    /// Enemies still waiting to spawn, in order.
    pub spawn_queue: Vec<EnemyKind>,
    /// Total enemies spawned so far this stage (drives bonus marking).
    pub spawned_total: u32,
    pub freeze_ticks: u32,
    pub shovel_timer: u32,
    pub base_destroyed: bool,
    pub score_path: PathBuf,

    acc_ms: u64,
    spawn_timer: u32,
    next_enemy_id: u64,
    spawn_rotation: usize,
    shovel_saved: Vec<(Pos, Tile)>,
    pending_end: Option<(GameState, u32)>,
    state_since: u64,
    last_title_dir: Option<Dir>,
}

impl Engine {
    pub fn new(seed: u64, stage: u32, score_path: impl Into<PathBuf>) -> Engine {
        let stage = stage.clamp(1, TOTAL_STAGES);
        let path = score_path.into();
        let high_score = load_high_score(&path);
        let map = builtin_map(stage);
        let mut engine = Engine {
            state: GameState::Title,
            stage,
            selected_stage: stage,
            map,
            player: None,
            enemies: Vec::new(),
            bullets: Vec::new(),
            powerups: Vec::new(),
            effects: Vec::new(),
            score: 0,
            lives: 3,
            high_score,
            rng: Rng::new(seed),
            tick_count: 0,
            spawn_queue: Vec::new(),
            spawned_total: 0,
            freeze_ticks: 0,
            base_destroyed: false,
            score_path: path,
            acc_ms: 0,
            spawn_timer: 0,
            next_enemy_id: 1,
            spawn_rotation: 0,
            shovel_saved: Vec::new(),
            shovel_timer: 0,
            pending_end: None,
            state_since: 0,
            last_title_dir: None,
        };
        engine.load_stage();
        engine.state = GameState::Title;
        engine
    }

    /// Enemies left to defeat on the current stage (queue + alive).
    pub fn remaining_enemies(&self) -> usize {
        self.spawn_queue.len() + self.enemies.len()
    }

    fn set_state(&mut self, state: GameState) {
        self.state = state;
        self.state_since = self.tick_count;
        self.last_title_dir = None;
    }

    fn input_ready(&self) -> bool {
        const GRACE: u64 = 12;
        self.tick_count.saturating_sub(self.state_since) >= GRACE
    }

    fn load_stage(&mut self) {
        self.map = builtin_map(self.stage);
        self.base_destroyed = false;
        let spawn = self.map.player_spawns[0];
        self.player = Some(Player::new(spawn));
        self.enemies.clear();
        self.bullets.clear();
        self.powerups.clear();
        self.effects.clear();
        self.spawn_queue = wave_composition(self.stage);
        self.spawned_total = 0;
        self.spawn_timer = 30;
        self.next_enemy_id = 1;
        self.spawn_rotation = 0;
        self.freeze_ticks = 0;
        self.shovel_saved.clear();
        self.shovel_timer = 0;
        self.pending_end = None;
    }

    /// Start a fresh campaign run from the given stage.
    pub fn start_game(&mut self, stage: u32) {
        self.score = 0;
        self.lives = 3;
        self.stage = stage.clamp(1, TOTAL_STAGES);
        self.load_stage();
        self.set_state(GameState::Playing);
    }

    /// Restart the current stage, keeping the accumulated score.
    pub fn restart_stage(&mut self) {
        self.lives = 3;
        self.load_stage();
        self.set_state(GameState::Playing);
    }

    pub fn restart_game(&mut self) {
        self.selected_stage = 1;
        self.start_game(1);
    }

    /// Advance the simulation by `dt_ms` real milliseconds using fixed steps.
    pub fn tick(&mut self, dt_ms: u64, input: &InputState) {
        self.acc_ms += dt_ms.min(250);
        while self.acc_ms >= TICK_MS {
            self.acc_ms -= TICK_MS;
            self.step(input);
        }
    }

    fn step(&mut self, input: &InputState) {
        self.tick_count += 1;
        if input.quit {
            return;
        }
        match self.state {
            GameState::Title => self.step_title(input),
            GameState::Playing => self.step_playing(input),
            GameState::Paused => {
                if input.pause && self.input_ready() {
                    self.set_state(GameState::Playing);
                } else if input.restart {
                    self.restart_stage();
                }
            }
            GameState::StageClear => {
                if input.fire && self.input_ready() {
                    if self.stage >= TOTAL_STAGES {
                        self.finish_game();
                        self.set_state(GameState::Victory);
                    } else {
                        self.stage += 1;
                        self.load_stage();
                        self.set_state(GameState::Playing);
                    }
                }
            }
            GameState::GameOver | GameState::Victory => {
                if (input.fire || input.restart) && self.input_ready() {
                    self.restart_game();
                }
            }
        }
    }

    fn step_title(&mut self, input: &InputState) {
        if let Some(dir) = input.dir {
            if self.last_title_dir != Some(dir) {
                if dir == Dir::Left {
                    self.selected_stage = self.selected_stage.saturating_sub(1).max(1);
                } else if dir == Dir::Right {
                    self.selected_stage = (self.selected_stage + 1).min(TOTAL_STAGES);
                }
            }
        }
        self.last_title_dir = input.dir;
        if input.fire && self.input_ready() {
            let stage = self.selected_stage;
            self.start_game(stage);
        }
    }

    fn step_playing(&mut self, input: &InputState) {
        if input.pause && self.input_ready() {
            self.set_state(GameState::Paused);
            return;
        }
        if input.restart && self.input_ready() {
            self.restart_stage();
            return;
        }

        self.update_effects();
        self.update_timers();

        if let Some((next, left)) = &mut self.pending_end {
            *left = left.saturating_sub(1);
            if *left == 0 {
                let target = *next;
                self.pending_end = None;
                self.finish_game();
                self.set_state(target);
                return;
            }
        }

        self.update_player(input);
        self.update_enemies();
        self.spawn_wave();
        self.update_bullets();
        self.bullet_vs_bullet();
        self.update_powerups();

        if self.pending_end.is_none()
            && self.spawn_queue.is_empty()
            && self.enemies.is_empty()
            && !self.base_destroyed
        {
            self.set_state(GameState::StageClear);
        }
    }

    fn finish_game(&mut self) {
        if self.score > self.high_score {
            self.high_score = self.score;
            let path = self.score_path.clone();
            save_high_score(&path, self.score);
        }
    }
}
