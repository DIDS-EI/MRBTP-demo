from .base import Scene, SceneSpec

__all__ = ["Scene", "SceneSpec", "RestaurantBrunchScene", "GardenScene", "R1LabScene"]


def __getattr__(name):
    if name == "RestaurantBrunchScene":
        from .restaurant_brunch import RestaurantBrunchScene
        return RestaurantBrunchScene
    if name == "GardenScene":
        from .garden import GardenScene
        return GardenScene
    if name == "R1LabScene":
        from .r1_lab import R1LabScene
        return R1LabScene
    raise AttributeError(name)
