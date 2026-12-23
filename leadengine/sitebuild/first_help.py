"""What to do right now, until someone is there: one safe, simple step for every problem people pick on the page.
Only things a layperson can do without tools and without risk; anything with gas, power, height or sewage says stay away."""

NOW: dict[str, str] = {
    # plumber
    "No hot water": "Electric heater: check if its breaker is off. Gas heater: look if the small flame is on. If you smell gas, leave the house and call the gas company first.",
    "Toilet won't flush or keeps running": "Turn the small valve behind the toilet to the right until the water stops. You can still flush once with a bucket.",
    "Sink or shower drains slowly": "Stop using it, and leave the drain cleaner in the bottle. It rarely clears a deep clog and can hurt old pipes.",
    "Water stain on the ceiling": "Put a bucket under it and turn off the main water valve. If the ceiling hangs down, stay out from under it.",
    "Low water pressure": "Check one tap, then the others. Only one is weak: clean its little screen. All are weak: look if the main valve is fully open.",
    "Sewage smell or gurgling": "Stop using water in the house, also the washing machine. Open a window and keep children and pets away from the drains.",
    "Water bill jumped": "Close every tap and look at the water meter. If it still moves, water is running somewhere.",
    "New stove or dryer needs gas": "Leave the old connection alone and take a photo of it and of the label on the new appliance. Send us both.",
    # hvac
    "Air is warm but the AC runs": "Look at the filter. If it is grey, change it. Still warm after an hour? Switch the system off at the thermostat.",
    "Ice on the outdoor lines": "Switch cooling off and leave only the fan on, so the ice can melt. Running it frozen can break the compressor.",
    "Furnace won't start": "Check the thermostat's batteries, the breaker and the filter. If you smell gas, leave the house and call the gas company first.",
    "One room is always too hot": "Open the vents in that room fully and move furniture away from them. Tell us if it helps a little or not at all.",
    "Bills went up this summer": "Change the filter and note the age of the unit. It is on the label outside.",
    "Unit is loud or rattles": "Switch it off if it bangs or grinds. A rattle can wait a day; a grinding motor can't.",
    "Dust comes back in a day": "Change the filter and look at the vents. A dark ring around them is a good photo to send us.",
    "Garage or addition has no AC": "Measure the room and count the windows. With that we can tell you the size and a price range on the phone.",
    # electrician
    "Breaker keeps tripping": "Unplug everything on that circuit, then switch it on once. If it trips again with nothing plugged in, leave it off.",
    "Lights flicker or dim": "One lamp: change the bulb. Several rooms at once: switch off big appliances and call the same day.",
    "Outlet is warm or dead": "Unplug everything from it and switch off its breaker. Don't use it again until someone has looked.",
    "No room left in the panel": "Take a photo of the open panel door with the labels, no tools needed. It tells us most of what we need.",
    "Need a car charger": "Send us a photo of the panel and measure the way from it to the parking spot.",
    "Power goes out often": "Ask a neighbor if theirs goes out too. If yes, it's the power company. If not, it's in your house.",
    "Old two-prong outlets": "Don't use adapters for heaters, fridges or computers. Count the outlets, so we can give you a price.",
    "Dark driveway or yard": "Walk it once after dark and mark the spots where you'd want light.",
    # roofing
    "Stain on the ceiling": "Put a bucket under it and take a photo with a coin next to the stain. If it grows by tomorrow, water is still coming in.",
    "Shingles in the yard": "Stay off the roof. Take photos from the ground on all sides, and keep one shingle to show us.",
    "Gutters overflow": "Look from the ground during rain where it spills first. That's usually where the blockage is.",
    "Attic is hot and damp": "Check that nothing covers the vents along the edges. Don't step between the beams.",
    "Roof is near 20 years old": "Look for bald spots and curled edges from across the street, and note the year it was put on if you know it.",
    "Hail last night": "Take photos of dents on the gutters, the car and the AC today. Your insurer will ask for the date.",
    "Water pools on a flat roof": "Clear leaves from the drain only if you can reach it safely. Water that stands longer than two days is a problem.",
    "Selling the house soon": "Have the roof looked at before the buyer's inspector does. A small repair now saves a long talk later.",
    # landscaping
    "Grass is patchy": "Water early in the morning, less often but longer. Don't mow shorter than three inches.",
    "Beds are full of weeds": "Pull them after rain, roots and all, before they flower. Then cover the soil.",
    "Yard got away from me": "Take two photos, front and back. We can give you a price from those.",
    "Sprinkler head is broken": "Turn that zone off at the controller, so you don't water the sidewalk.",
    "I want it done every week": "Tell us the size of the yard and if there's a gate, and which day suits you.",
    "Backyard has no place to sit": "Stand where you'd like to sit at six in the evening. If the sun is right there, that's the spot.",
    "Leaves everywhere": "Rake them off the grass first; the beds can wait a week.",
    "Front yard looks plain": "Take a photo from across the street. That's the view that counts.",
    # tree service
    "Limb over the roof": "Don't cut it yourself. Take a photo from two sides and keep the room under it free in a storm.",
    "Tree is dead or bare": "Keep children, cars and seats out from under it. Dead limbs fall without wind.",
    "Tree is leaning more": "Look at the ground on the other side. If the soil is lifting, stay away and call right now.",
    "Stump in the lawn": "Measure across it at the ground. With that number we can tell you a price.",
    "Limb came down in a storm": "Keep away from any wire near it, even if it looks dead. Take photos before anyone moves it.",
    "Mushrooms at the base": "Take a photo of them. It can mean the inside is rotting even when the leaves look fine.",
    # pest control
    "Droppings in the pantry": "Don't sweep them dry. Put on gloves, spray them wet, wipe them up and throw away open food.",
    "Trail of ants": "Follow it to where they come in and take a photo. Wipe the trail with soapy water, and don't spray the hole.",
    "Mud tubes on the wall": "Leave them as they are and take a photo. We can see from a fresh one if termites are active.",
    "Noise in the attic at night": "Note the time you hear it. Just after dark sounds like squirrels leaving; all night sounds like mice or rats.",
    "Bites when I wake up": "Look along the seams of the mattress with a flashlight. Don't move the bedding to other rooms.",
    "Can't use the yard": "Empty everything that holds water: saucers, toys, gutters. Mosquitoes need only a spoonful.",
    "Nest under the eaves": "Keep that door and window shut, and don't spray it from a ladder.",
    "Winged insects near a window": "Catch one in a jar or with tape. One insect tells us if it's termites or ants.",
    # house cleaning
    "No time on weekends": "Write down the three things you hate most. We start there.", "Guests coming this week": "Tell us which rooms they'll see. Bathroom, kitchen and hallway make the difference.",
    "Moving out on Friday": "Check your lease for what must be clean. The oven and the fridge are what most deposits hang on.", "Office looks tired": "Count desks, bathrooms and kitchens. That's enough for a first price.",
    "Dust after the remodel": "Change the filter of your heating or cooling first, or it blows the dust back.", "Guest checks in at 3": "Send us checkout time and address. We tell you right away if we can be there.",
    # moving
    "Moving at the end of the month": "Book early. The last days of the month are the busiest ones for every mover.", "Going to another state": "Make a list of the big things, room by room. The price depends on weight and distance.",
    "No time to pack": "Set aside what you need for the first two nights. We pack the rest.", "Third floor, no elevator": "Measure the sofa and the turn on the stairs. It saves an hour on the day.",
    "We're moving offices": "Decide the evening the computers go off. Everything else is planned around it.", "There's a piano": "Tell us if it's upright or grand, and count the steps on both ends.",
    # painting
    "Marks and scuffs on the walls": "Try a damp sponge on one spot. If the color comes off too, it's time for paint.", "Paint is peeling outside": "Built before 1978? Don't sand it, old paint can contain lead.",
    "Kitchen looks dated": "Open one cabinet door and look at the edge. Solid wood paints beautifully.", "Crack above the door": "Mark both ends with a pencil and the date. If it grows in a month, tell us.",
    "Can't choose a color": "Paint two big sheets of paper and move them around for a day. Light changes everything.", "New tenant moves in soon": "Send us the empty rooms' sizes and the day you get the keys.",
    # remodeling
    "Kitchen feels closed in": "Knock on the wall you'd like to lose and take a photo from both sides. We'll tell you if it carries weight.", "Tub nobody uses": "Measure from wall to wall. A shower fits in the same place in most bathrooms.",
    "Need another bedroom": "Ask the town what you may build, or ask us to. It decides everything else.", "Basement sits empty": "Tape a square of plastic to the floor for a day. Wet underneath means we start with the water.",
    "House is stuck in the 80s": "Start with the room you use every day. One finished room beats three half-done ones.", "Deck boards are rotting": "Push a screwdriver into the beams underneath. If it goes in easily, stay off the deck.",
    # junk removal
    "Garage is full": "Take one photo from the door. We can tell you the price from that.", "Old couch has to go": "Measure the doorway if it was a tight fit coming in.",
    "Fridge stopped working": "Empty it, leave the door open and put a towel under it.", "Clearing a parent's house": "Take out papers, photos and keys first. We stop and ask when we find more.",
    "Remodel left a pile": "Keep paint, solvents and tires apart. They need their own way out.", "Project all week": "A dumpster is cheaper than two pickups. Check that the driveway is free.",
    # garage door
    "Loud bang and it won't open": "That's usually the spring. Don't lift the door and don't touch the cables; they are under heavy tension.", "Door reverses halfway down": "Wipe the two little sensors near the floor and look for something in the way.",
    "Door is crooked": "Stop using it and unplug the opener, so nobody presses the button by mistake.", "Remote stopped working": "Change the battery, then try the button on the wall. If that works, it's only the remote.",
    "Noisy when it moves": "Look, but keep your fingers away from the rollers. A short video with sound helps us a lot.", "Door looks old": "Take a photo from the street. We can show you new ones in that picture.",
    # auto repair
    "Squeal when I brake": "You can still drive a few days, but not when it grinds. Metal on metal means stop.", "Warning light came on": "Steady: come by this week. Flashing: stop as soon as it's safe.",
    "Car won't start": "Listen: fast clicking is mostly the battery, one click the starter. Tell us which.", "Knocking over bumps": "Drive slowly over a speed bump with the window down and note which corner it comes from.",
    "Pulls to one side": "Check the tire pressure first. It's the most common reason and costs nothing.", "AC blows warm": "Don't refill it with a can from the store. Too much gas breaks more than too little.",
    "Buying a used car": "Ask for the service book and don't pay before someone had it on a lift.", "Service is due": "Look up the mileage and the date of the last oil change. It's often on a sticker in the door.",
    # water damage
    "Water on the floor now": "Turn off the main valve. Don't step into the water if it can reach an outlet; switch the power off first.", "Musty smell": "Look behind furniture on outside walls. Don't wipe mold dry, and keep the door to that room shut.",
    "Ceiling is bulging": "Stay out from under it and empty the room above if you can. Turn off the water.", "Sewage backed up": "Stay out of it, keep children and pets away, and don't run any water.",
    "Walls feel damp": "Move furniture a hand's width away and take photos. Drying fast matters more than drying warm.", "Insurance wants photos": "Take them before you clean anything: the whole room first, then the details, then the cause.",
}
