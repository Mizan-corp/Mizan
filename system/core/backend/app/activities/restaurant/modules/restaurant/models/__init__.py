"""The restaurant's tables. `prototypes` are the ones of the screens that are being replaced: they go one release
after those screens do."""
from .floor import RestaurantHall, RestaurantHallTable
from .menu import RestaurantDish, RestaurantDishOption, RestaurantOption, RestaurantOptionGroup, RestaurantSoldOut
from .prototypes import RestaurantRecipe, RestaurantRecipeItem, RestaurantTable, RestaurantWasteLog
from .stations import RestaurantStation, RestaurantStationItem

__all__ = ["RestaurantDish", "RestaurantDishOption", "RestaurantHall", "RestaurantHallTable", "RestaurantOption",
           "RestaurantOptionGroup", "RestaurantRecipe", "RestaurantRecipeItem", "RestaurantSoldOut", "RestaurantStation",
           "RestaurantStationItem", "RestaurantTable", "RestaurantWasteLog"]
