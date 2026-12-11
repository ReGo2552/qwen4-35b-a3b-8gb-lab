//! Game logic module tree.
//!
//! Everything under [`game`] is strictly decoupled from `ratatui`/`crossterm`
//! so the whole simulation is deterministically testable with `cargo test`.

pub mod ai;
pub mod engine;
pub mod entities;
pub mod map;
pub mod rng;
pub mod types;

pub use engine::Engine;
pub use types::{Dir, GameState, InputState, Pos};
