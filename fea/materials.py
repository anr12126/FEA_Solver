"""Linear-elastic material definitions."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class LinearElasticMaterial:
    """Properties required for a linear-elastic isotropic material."""

    name: str
    youngs_modulus: float
    poisson_ratio: float
    density: float | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Material name must not be empty")
        if not math.isfinite(self.youngs_modulus) or self.youngs_modulus <= 0:
            raise ValueError("Young's modulus must be finite and positive")
        if (
            not math.isfinite(self.poisson_ratio)
            or not -1.0 < self.poisson_ratio < 0.5
        ):
            raise ValueError("Poisson's ratio must be greater than -1 and less than 0.5")
        if self.density is not None and (
            not math.isfinite(self.density) or self.density <= 0
        ):
            raise ValueError("Density must be finite and positive")


BUILT_IN_MATERIALS = {
    "steel": LinearElasticMaterial(
        name="steel",
        youngs_modulus=200e9,
        poisson_ratio=0.3,
        density=7850.0,
    ),
    "aluminum": LinearElasticMaterial(
        name="aluminum",
        youngs_modulus=69e9,
        poisson_ratio=0.33,
        density=2700.0,
    ),
}


def list_materials() -> tuple[str, ...]:
    """Return the names of available built-in materials."""

    return tuple(sorted(BUILT_IN_MATERIALS))


def get_material(name: str) -> LinearElasticMaterial:
    """Return a built-in material by case-insensitive name."""

    try:
        return BUILT_IN_MATERIALS[name.strip().lower()]
    except (AttributeError, KeyError) as exc:
        available = ", ".join(list_materials())
        raise ValueError(
            f"Unknown material {name!r}. Available materials: {available}"
        ) from exc
