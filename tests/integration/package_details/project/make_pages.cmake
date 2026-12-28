file(READ "${from}" text)
file(MAKE_DIRECTORY "${to}")
file(WRITE "${to}/page.txt" "${text}")
