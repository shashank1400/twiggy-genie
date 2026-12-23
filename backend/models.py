from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
CITIES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}
ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
ALIASES = {"peanuts":"peanut", "eggs":"egg", "milk":"dairy",
           "tree nuts":"tree_nut", "tree nut":"tree_nut", "tree_nuts":"tree_nut",
           "soya":"soy", "prawns":"shellfish", "shrimp":"shellfish"}
def normalize_allergens(items: list[str]) -> list[str]:
    result = []
    for item in items:
        k = item.strip().lower().replace("-", "_")
        k = ALIASES.get(k, k)
        if k not in ALLERGENS:
            raise ValueError(f"Unknown allergen: {item}. Supported labels: {', '.join(sorted(ALLERGENS))}")
        result.append(k)
    return sorted(set(result))

class Profile(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = Field(default=500, ge=1, le=100000)
    address: str = Field(default="", max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    @field_validator("city")
    @classmethod
    def valid_city(cls, city: str) -> str:
        city = city.strip()
        city = {"bangalore": "Bengaluru", "new delhi":"Delhi"}.get(city.lower(), city)
        for valid in CITIES:
            if valid.lower() == city.lower(): return valid
        raise ValueError("City not supported")
    @field_validator("allergens")
    @classmethod
    def validated_allergens(cls, values: list[str]) -> list[str]:
        return normalize_allergens(values)
    @model_validator(mode="after")
    def coordinate_pair(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply both latitude and longitude")
        return self

class Signup(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    profile: Profile

class Login(BaseModel):
    email: str
    password: str = Field(max_length=128)

class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int

class Restaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    dishes: list[Dish]

class CartItem(BaseModel):
    dish: Dish
    quantity: int
    subtotal: int

class Cart(BaseModel):
    items: list[CartItem]
    total: int
    eta_minutes: int
    version: int
    budget: int

class Preview(BaseModel):
    cart: Cart
    confirmation_id: str
    expires_at: float
    requires_extra_confirmation: bool
    message: str

class Order(BaseModel):
    id: str
    items: list[CartItem]
    total: int
    status: str
    created_at: float
    eta_minutes: int

class SearchArgs(BaseModel):
    query: str = ""
    city: str | None = None
    cuisine: str | None = None
    max_price: int | None = Field(default=None, ge=1)
    min_rating: float = Field(default=0, ge=0, le=5)
    max_eta: int | None = Field(default=None, ge=1)
    min_spice: int = Field(default=1, ge=1, le=5)
    max_spice: int = Field(default=5, ge=1, le=5)
    diet: Diet | None = None
    exclude_allergens: list[str] = Field(default_factory=list)
    limit: int = Field(default=10, ge=1, le=30)
class CartArgs(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=0, le=100)
    operation: Literal["add","set","remove"] = "add"
class PlaceArgs(BaseModel):
    confirmation_id: str
    extra_confirmation: bool = False
