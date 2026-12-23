"""What jobs usually cost in the United States, so the new page can answer the question everybody has.

Read on 23 December 2026 from HomeGuide's cost guides (homeguide.com/costs/<page>, "2026" editions). They are national
ranges, not the business's own prices: the page says so, and the owner is asked for his own numbers. Other countries
and trades without a source get no numbers at all."""

from __future__ import annotations

from typing import Any

SOURCE = {"name": "HomeGuide", "year": 2026, "url": "https://homeguide.com/costs"}
# (job, from, to, "per ..." or "", service on the page it belongs to, page the numbers come from)
Row = tuple[str, int, int, str, str, str]
PRICES: dict[str, list[Row]] = {
    "plumber": [
        ("Clear a blocked drain", 100, 275, "", "Drain cleaning", "plumber-cost"), ("Fix a leak", 150, 850, "", "Leak repair", "plumber-cost"),
        ("Repair a toilet", 100, 300, "", "Toilets, faucets and sinks", "plumber-cost"), ("Put in a new faucet", 120, 300, "", "Toilets, faucets and sinks", "plumber-cost"),
        ("Repair a water heater", 150, 700, "", "Water heaters", "plumber-cost"), ("Put in a new water heater", 600, 1800, "", "Water heaters", "plumber-cost"),
        ("Clean the sewer line", 150, 800, "", "Sewer lines", "plumber-cost"), ("Repair a pipe", 400, 2000, "", "Pipe repair and repiping", "plumber-cost"),
        ("Repair a gas line", 100, 250, "", "Gas lines", "plumber-cost"), ("Repair a water softener", 150, 600, "", "Water treatment", "plumber-cost")],
    "hvac": [
        ("Visit and diagnosis", 75, 200, "", "AC repair", "hvac-repair-cost"), ("Yearly tune-up", 70, 200, "", "Maintenance", "ac-repair-cost"), ("New capacitor for the AC", 100, 250, "", "AC repair", "ac-repair-cost"),
        ("Refrigerant recharge", 100, 600, "", "AC repair", "ac-repair-cost"), ("Blower motor repair", 300, 900, "", "Heating repair", "ac-repair-cost"), ("Clean the ducts, 2,000 sq ft home", 400, 800, "", "Ductwork", "air-duct-cleaning-cost"),
        ("New heat pump, 1,500 sq ft home", 8000, 10500, "", "Heating installation", "heat-pump-cost")],
    "electrician": [
        ("Small electrical repair", 150, 600, "", "Troubleshooting", "electrician-cost-per-hour"), ("Replace a breaker", 100, 260, "", "Panel upgrades", "electrician-cost-per-hour"), ("Swap a ceiling fan", 150, 500, "", "Ceiling fans", "ceiling-fan-installation-cost"),
        ("Smoke detector or doorbell", 140, 350, "", "Smoke and CO detectors", "electrician-cost-per-hour"), ("Run a new circuit", 250, 900, "", "Rewiring", "electrician-cost-per-hour"), ("Panel from 100 to 200 amps", 1300, 1600, "", "Panel upgrades", "cost-to-replace-electrical-panel"),
        ("Rewire a 1,000 sq ft home", 5000, 17000, "", "Rewiring", "cost-to-rewire-a-house"), ("Whole-house generator, installed", 6000, 11000, "", "Generators", "generator-cost")],
    "roofing": [
        ("Fix a small leak", 150, 1000, "", "Roof repair", "roof-repair-cost"), ("Replace missing shingles", 100, 300, "", "Storm and hail damage", "roof-repair-cost"), ("New vent boot", 75, 150, "", "Skylights and vents", "roof-repair-cost"),
        ("Repair the flashing", 200, 500, "", "Roof repair", "roof-repair-cost"), ("Clean the gutters", 100, 250, "", "Gutters", "gutter-cleaning-cost"), ("New gutters, 1,500 sq ft home", 1800, 3800, "", "Gutters", "gutter-installation-cost"),
        ("New roof, 2,000 sq ft home", 6700, 13400, "", "Roof replacement", "roof-replacement-cost")],
    "landscaping": [
        ("Mow a quarter acre", 45, 65, "per visit, weekly", "Lawn mowing", "lawn-mowing-cost"), ("Overgrown lawn, one time", 70, 150, "", "Cleanups", "lawn-mowing-cost"), ("Full care, quarter acre", 200, 400, "per month", "Lawn mowing", "lawn-care-prices"),
        ("Aerate a quarter acre", 150, 200, "", "Fertilizing", "lawn-aeration-cost"), ("New sod, 1,000 sq ft", 1000, 2000, "", "Sod and seeding", "sod-installation-cost"), ("Drip irrigation", 300, 1200, "", "Irrigation", "lawn-care-prices"),
        ("New flower bed", 1200, 4000, "", "Mulch and beds", "lawn-care-prices"), ("Garden design, medium size", 700, 3000, "", "Landscape design", "landscape-design-cost")],
    "tree service": [
        ("Remove a small tree, under 30 ft", 200, 500, "", "Tree removal", "tree-removal-cost"), ("Remove a medium tree, 30 to 60 ft", 500, 1500, "", "Tree removal", "tree-removal-cost"), ("Remove a large tree, 60 to 80 ft", 850, 2000, "", "Tree removal", "tree-removal-cost"),
        ("Trim a tree up to 30 ft", 250, 700, "", "Trimming and pruning", "tree-trimming-cost"), ("Trim a tree of 30 to 60 ft", 600, 1200, "", "Trimming and pruning", "tree-trimming-cost"), ("Grind a 24-inch stump", 50, 150, "", "Stump grinding", "stump-grinding-cost")],
    "pest control": [
        ("Ants", 200, 300, "one visit", "Ants and roaches", "exterminator-cost"), ("Cockroaches", 100, 600, "one visit", "Ants and roaches", "exterminator-cost"), ("Mice and rats", 150, 600, "one visit", "Rodents", "exterminator-cost"),
        ("Wasps and hornets", 300, 700, "one visit", "Wasps and stinging insects", "exterminator-cost"), ("Mosquitoes", 80, 150, "per visit", "Mosquitoes", "mosquito-control-cost"), ("Bed bugs", 300, 500, "per room", "Bed bugs", "exterminator-cost"),
        ("Regular visits, every 3 months", 100, 300, "per visit", "Prevention plan", "exterminator-cost")],
    "house cleaning": [
        ("2 bedrooms, 1 bath", 90, 120, "regular clean", "Regular cleaning", "house-cleaning-prices"), ("3 bedrooms, 2 baths", 135, 180, "regular clean", "Regular cleaning", "house-cleaning-prices"), ("4 bedrooms, 3 baths", 140, 200, "regular clean", "Regular cleaning", "house-cleaning-prices"),
        ("3 bedrooms, 2 baths, deep", 180, 280, "", "Deep cleaning", "house-cleaning-prices"), ("3 bedrooms, 2 baths, moving out", 180, 300, "", "Move-in and move-out", "house-cleaning-prices")],
    "moving": [
        ("Studio or 1 bedroom, local", 300, 800, "", "Apartment moves", "moving-company-costs"), ("2 to 3 bedrooms, local", 900, 2800, "", "Local moves", "moving-company-costs"), ("4 to 5 bedrooms, local", 1800, 6000, "", "Local moves", "moving-company-costs"),
        ("2 to 3 bedrooms, long distance", 1300, 9500, "", "Long distance", "moving-company-costs"), ("Upright piano", 100, 350, "", "Pianos and heavy items", "piano-moving-cost"), ("Grand piano", 250, 650, "", "Pianos and heavy items", "piano-moving-cost")],
    "painting": [
        ("Bathroom", 150, 400, "", "Interior painting", "cost-to-paint-a-room"), ("Bedroom", 350, 850, "", "Interior painting", "cost-to-paint-a-room"), ("Living room", 600, 2000, "", "Interior painting", "cost-to-paint-a-room"),
        ("Inside of a 1,500 sq ft home", 4500, 6000, "", "Interior painting", "cost-to-paint-interior-of-house"), ("Kitchen cabinets", 2000, 6500, "", "Cabinets", "cost-to-paint-kitchen-cabinets"), ("Small hole in the drywall", 300, 500, "", "Drywall repair", "drywall-repair-cost")],
    "remodeling": [
        ("Bathroom, small update", 3500, 7500, "", "Bathrooms", "bathroom-remodel-cost"), ("Bathroom, complete", 8800, 25000, "", "Bathrooms", "bathroom-remodel-cost"), ("Kitchen, small update", 4000, 18000, "", "Kitchens", "kitchen-remodel-cost"),
        ("Kitchen, complete", 15000, 50000, "", "Kitchens", "kitchen-remodel-cost"), ("Deck, 12 by 12 ft", 3600, 7200, "", "Decks and porches", "cost-to-build-a-deck"), ("Basement, 1,000 sq ft", 30000, 40000, "", "Basements", "cost-to-finish-a-basement"),
        ("Extra room, 10 by 20 ft", 25000, 50000, "", "Additions", "home-addition-cost")],
    "junk removal": [
        ("One or two items", 70, 100, "", "Household junk", "junk-removal-prices"), ("A quarter of the truck", 100, 150, "", "Household junk", "junk-removal-prices"), ("Half the truck", 200, 300, "", "Estate and move-out", "junk-removal-prices"),
        ("The whole truck", 400, 450, "", "Estate and move-out", "junk-removal-prices"), ("Mattress", 70, 100, "", "Furniture and mattresses", "junk-removal-prices"), ("Sectional sofa", 200, 375, "", "Furniture and mattresses", "junk-removal-prices"),
        ("Dumpster for a week", 280, 500, "", "Dumpster rental", "dumpster-rental-prices")],
    "garage door": [
        ("New spring", 150, 350, "", "Broken springs", "garage-door-spring-replacement-cost"), ("Cable repair", 150, 350, "", "Off-track doors", "garage-door-repair-cost"), ("Opener repair", 100, 200, "", "Openers", "garage-door-repair-cost"),
        ("New tracks", 125, 300, "", "Off-track doors", "garage-door-repair-cost"), ("Yearly check and tune-up", 100, 250, "", "Maintenance", "garage-door-repair-cost"), ("New single door, installed", 700, 2700, "", "New doors", "garage-door-installation-cost")],
    "water damage": [
        ("Small leak in one spot", 150, 500, "", "Structural drying", "water-damage-restoration-cost"), ("Standing water in a room", 1500, 5000, "", "Water removal", "water-damage-restoration-cost"), ("Mold in a bathroom", 500, 2000, "", "Mold cleanup", "mold-removal-cost"),
        ("Mold, small area", 500, 1500, "", "Mold cleanup", "mold-removal-cost")],
}
PRICES["dumpster rental"] = PRICES["junk removal"]
MOVES = {      # what makes the job cheaper or dearer, in the customer's words
    "": ["How easy it is to get to", "Parts: a standard one or a special order", "Nights, weekends and holidays"],
    "landscaping": ["Size of the yard", "Slopes, gates and trees in the way", "How often we come"], "tree service": ["Height of the tree", "Wires, roofs and fences close by", "What happens with the wood"],
    "house cleaning": ["Size of the home and number of baths", "Time since the last deep clean", "Pets, ovens, windows and other extras"], "moving": ["How much there is to carry", "Stairs, elevators and long walks", "Distance and the day of the week"],
    "painting": ["Size and height of the room", "Repairs before the paint", "Number of coats and colors"], "remodeling": ["Moving walls, pipes or wires", "The materials you pick", "What we find behind the old walls"],
    "junk removal": ["How much of the truck it fills", "Stairs and long carries", "Paint, tires and other special waste"], "roofing": ["Size and slope of the roof", "Material you choose", "Wood that has to be replaced underneath"],
    "pest control": ["What it is and how far it has spread", "Size of the home", "One visit or a plan"], "water damage": ["How long it has been wet", "Clean water or sewage", "Walls and floors that have to come out"]}


def guide(niche: str, country: str | None, services: list[str] | None = None, limit: int = 8) -> dict[str, Any] | None:
    """Rows for the price guide, or None when there is no honest number to show."""
    rows = PRICES.get(niche) if (country or "US") == "US" else None
    if not rows:
        return None
    if services:
        fit = [r for r in rows if r[4] in services]
        rows = fit if len(fit) >= 4 else rows
    rows = rows[:limit]
    top = max(r[2] for r in rows)
    # square root scale: a $275 job stays visible next to a $13,400 one
    at = lambda v: round(100 * (v / top) ** 0.5, 1)                 # noqa: E731
    return {"rows": [{"job": j, "low": a, "high": b, "per": p, "svc": s, "x": at(a), "w": round(max(3.0, at(b) - at(a)), 1), "src": f"{SOURCE['url']}/{u}"} for j, a, b, p, s, u in rows],
            "moves": MOVES.get(niche, MOVES[""]), "source": SOURCE}
