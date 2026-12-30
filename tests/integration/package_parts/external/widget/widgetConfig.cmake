add_executable(Widget::widget IMPORTED)
set_target_properties(Widget::widget PROPERTIES IMPORTED_LOCATION
  "${CMAKE_CURRENT_LIST_DIR}/widget.sh")
