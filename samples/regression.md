# Linear Regression

Linear regression predicts a number $y$ from an input $x$. The model is

$$\hat{y} = w x + b$$

Here $w$ is the slope and $b$ is the intercept.

## Measuring error

We use the mean squared error (MSE):

$$\mathrm{MSE} = \frac{1}{n}\sum_{i=1}^{n} (y_i - \hat{y}_i)^2$$

| Hours studied | Score | Predicted |
|---------------|-------|-----------|
| 1             | 52    | 50        |
| 2             | 58    | 60        |
| 3             | 71    | 70        |

The squared errors are 4, 4 and 1, so the MSE is 3.

## Code

```python
from sklearn.linear_model import LinearRegression

model = LinearRegression()
model.fit(X_train, y_train)  # R² is close to 1 for a good fit
print(f"{model.score(X_test, y_test):.2f}")
```

Do not extrapolate far outside the training data.
