//! Les deux symboles que les pilotes NVIDIA et AMD lisent dans la table d'exportation du programme lui-meme.

use std::path::PathBuf;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    if std::env::var_os("CARGO_FEATURE_CARTE_DEDIEE").is_none() {
        return;
    }
    let symboles = ["NvOptimusEnablement", "AmdPowerXpressRequestHighPerformance"];
    if std::env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc") {
        symboles.iter().for_each(|s| println!("cargo:rustc-link-arg-bins=/EXPORT:{s},DATA"));
    } else {
        // Sans les outils de Microsoft, la liste des exportations passe par un fichier .def.
        let def = PathBuf::from(std::env::var("OUT_DIR").expect("OUT_DIR")).join("carte.def");
        let lignes: String = symboles.iter().map(|s| format!("    {s} DATA\n")).collect();
        std::fs::write(&def, format!("EXPORTS\n{lignes}")).expect("ecriture de carte.def");
        println!("cargo:rustc-link-arg-bins={}", def.display());
    }
}
